"""Reusable document pipeline: validation, storage, text extraction (PDF/DOCX/OCR), section tagging, chunking."""

from __future__ import annotations

import hashlib
import io
import re
import shutil
import uuid
from dataclasses import dataclass, field
from pathlib import Path

from app.core.config import get_settings
from app.core.logging import get_logger

log = get_logger(__name__)

ALLOWED = {
    ".pdf": ("application/pdf", [b"%PDF-"]),
    ".docx": ("application/vnd.openxmlformats-officedocument.wordprocessingml.document", [b"PK\x03\x04"]),
}
CHUNK_CHARS = 1200
CHUNK_OVERLAP = 150
DOCX_PARAGRAPHS_PER_PAGE = 40
MIN_TEXT_CHARS_PER_PAGE = 20

_SECTION_RE = re.compile(
    r"^\s*((?:section|rule|regulation|clause|article|para(?:graph)?|chapter|schedule|annexure|part)\s+[\w.()\-]+"
    r"|\d+(?:\.\d+){1,4}\.?(?=\s)"
    r"|[IVXLC]+\.\s)",
    re.IGNORECASE,
)


class UploadValidationError(ValueError):
    pass


@dataclass
class ExtractedPage:
    page_number: int
    text: str
    ocr: bool = False


@dataclass
class ExtractionResult:
    pages: list[ExtractedPage]
    ocr_required_pages: list[int] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def total_chars(self) -> int:
        return sum(len(p.text) for p in self.pages)


@dataclass
class Chunk:
    chunk_index: int
    page_number: int
    section_ref: str | None
    text: str


@dataclass
class StoredFile:
    path: Path
    file_name: str
    mime_type: str
    size: int
    sha256: str


def validate_and_store(file_name: str, data: bytes, subdir: str) -> StoredFile:
    settings = get_settings()
    ext = Path(file_name).suffix.lower()
    if ext not in ALLOWED:
        raise UploadValidationError(f"Unsupported file type {ext or '(none)'}; only PDF and DOCX are accepted.")
    max_bytes = settings.max_upload_mb * 1024 * 1024
    if len(data) == 0:
        raise UploadValidationError("File is empty.")
    if len(data) > max_bytes:
        raise UploadValidationError(f"File exceeds the {settings.max_upload_mb} MB limit.")
    mime, magics = ALLOWED[ext]
    if not any(data.startswith(m) for m in magics):
        raise UploadValidationError("File content does not match its extension.")
    safe_name = re.sub(r"[^A-Za-z0-9._ -]", "_", Path(file_name).name)[:200] or f"upload{ext}"
    digest = hashlib.sha256(data).hexdigest()
    target_dir = settings.storage_dir / subdir
    target_dir.mkdir(parents=True, exist_ok=True)
    path = target_dir / f"{uuid.uuid4().hex}{ext}"
    path.write_bytes(data)
    return StoredFile(path=path, file_name=safe_name, mime_type=mime, size=len(data), sha256=digest)


def sha256_of(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def delete_file(path: str | Path) -> None:
    try:
        Path(path).unlink(missing_ok=True)
    except OSError as exc:  # pragma: no cover
        log.warning("Could not delete %s: %s", path, exc)


def ocr_available() -> bool:
    if shutil.which("tesseract") is None:
        return False
    try:
        import pytesseract  # noqa: F401
    except ImportError:
        return False
    return True


def _ocr_page(page) -> str:
    import pytesseract
    from PIL import Image

    pix = page.get_pixmap(dpi=300)
    img = Image.open(io.BytesIO(pix.tobytes("png")))
    return pytesseract.image_to_string(img)


def extract_pdf(path: Path) -> ExtractionResult:
    import pymupdf

    pages: list[ExtractedPage] = []
    ocr_needed: list[int] = []
    warnings: list[str] = []
    can_ocr = ocr_available()
    with pymupdf.open(path) as doc:
        if doc.needs_pass:
            raise UploadValidationError("Encrypted PDFs are not supported.")
        for i, page in enumerate(doc, start=1):
            text = page.get_text("text") or ""
            # Tables: append a pipe-delimited rendering so numeric cells keep their row context.
            try:
                tables = page.find_tables()
                for t in tables.tables:
                    rows = t.extract()
                    if rows:
                        text += "\n[Table]\n" + "\n".join(" | ".join((c or "").strip() for c in row) for row in rows)
            except Exception:  # table detection is best-effort
                pass
            used_ocr = False
            if len(text.strip()) < MIN_TEXT_CHARS_PER_PAGE:
                if can_ocr:
                    try:
                        text = _ocr_page(page)
                        used_ocr = True
                    except Exception as exc:  # pragma: no cover
                        warnings.append(f"OCR failed on page {i}: {exc}")
                        ocr_needed.append(i)
                else:
                    ocr_needed.append(i)
            pages.append(ExtractedPage(page_number=i, text=text, ocr=used_ocr))
    return ExtractionResult(pages=pages, ocr_required_pages=ocr_needed, warnings=warnings)


def extract_docx(path: Path) -> ExtractionResult:
    import docx

    d = docx.Document(str(path))
    blocks: list[str] = []
    for p in d.paragraphs:
        if p.text.strip():
            blocks.append(p.text)
    for table in d.tables:
        rows = [" | ".join(c.text.strip() for c in row.cells) for row in table.rows]
        blocks.append("[Table]\n" + "\n".join(rows))
    pages = [
        ExtractedPage(page_number=n + 1, text="\n".join(blocks[i : i + DOCX_PARAGRAPHS_PER_PAGE]))
        for n, i in enumerate(range(0, max(len(blocks), 1), DOCX_PARAGRAPHS_PER_PAGE))
    ]
    return ExtractionResult(pages=pages, warnings=["DOCX has no fixed pages; page numbers are logical (40 paragraphs per page)."])


def extract_text(path: Path, mime_type: str) -> ExtractionResult:
    if mime_type == "application/pdf" or path.suffix.lower() == ".pdf":
        return extract_pdf(path)
    if path.suffix.lower() == ".docx":
        return extract_docx(path)
    raise UploadValidationError(f"Unsupported document type: {mime_type}")


def chunk_pages(pages: list[ExtractedPage], size: int = CHUNK_CHARS, overlap: int = CHUNK_OVERLAP) -> list[Chunk]:
    """Chunk per page (never across pages, so citations stay exact) and tag the most recent section heading."""
    chunks: list[Chunk] = []
    current_section: str | None = None
    idx = 0
    for page in pages:
        text = page.text.strip()
        if not text:
            continue
        # track section headings by line
        line_sections: list[tuple[int, str]] = []
        offset = 0
        for line in page.text.splitlines(keepends=True):
            m = _SECTION_RE.match(line)
            if m:
                line_sections.append((offset, m.group(1).strip().rstrip(".")))
            offset += len(line)
        start = 0
        while start < len(page.text):
            end = min(len(page.text), start + size)
            if end < len(page.text):
                # prefer to break on a sentence or line boundary
                cut = max(page.text.rfind("\n", start + size // 2, end), page.text.rfind(". ", start + size // 2, end))
                if cut > start:
                    end = cut + 1
            for off, sec in line_sections:
                if off <= end:
                    current_section = sec
            piece = page.text[start:end].strip()
            if piece:
                chunks.append(Chunk(chunk_index=idx, page_number=page.page_number, section_ref=current_section, text=piece))
                idx += 1
            if end >= len(page.text):
                break
            start = max(end - overlap, start + 1)
    return chunks
