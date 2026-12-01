"""Background ingestion for both corpora. Regulatory and plan data use separate tables throughout."""

from __future__ import annotations

import re
import threading
import uuid
from pathlib import Path

from sqlalchemy import delete, func, select

from app.agents.regulatory_research import RegulatoryDocumentContext, RegulatoryResearchAgent
from app.core.logging import get_logger
from app.engines.evidence import normalize_text
from app.database.models import (
    DocumentPage,
    ExtractionStatus,
    MiningPlan,
    PlanChunk,
    ProcessingStatus,
    RegulatoryChunk,
    RegulatoryDocument,
    RegulatoryProvision,
)
from app.database.session import session_scope
from app.llm.base import LLMError
from app.llm.provider import get_llm_provider
from app.llm.retry import call_with_retry
from app.services import document_service

log = get_logger(__name__)


def _embed(texts: list[str]) -> list[list[float]] | None:
    provider = get_llm_provider()
    if not provider.is_configured() or not texts:
        return None
    try:
        return call_with_retry(lambda: provider.embed(texts, task="document"))
    except LLMError as exc:
        log.warning("Embeddings unavailable; keyword retrieval only: %s", exc)
        return None


def _store_pages_and_chunks(db, corpus: str, document_id: uuid.UUID, result: document_service.ExtractionResult) -> int:
    ChunkModel = RegulatoryChunk if corpus == "regulatory" else PlanChunk
    fk = "document_id" if corpus == "regulatory" else "plan_id"
    db.execute(delete(DocumentPage).where(DocumentPage.corpus == corpus, DocumentPage.document_id == document_id))
    db.execute(delete(ChunkModel).where(getattr(ChunkModel, fk) == document_id))
    for p in result.pages:
        db.add(DocumentPage(corpus=corpus, document_id=document_id, page_number=p.page_number, text=p.text, ocr=p.ocr))
    chunks = document_service.chunk_pages(result.pages)
    vectors = _embed([c.text for c in chunks])
    for i, c in enumerate(chunks):
        db.add(ChunkModel(**{fk: document_id}, chunk_index=c.chunk_index, page_number=c.page_number,
                          section_ref=c.section_ref, text=c.text, embedding=vectors[i] if vectors else None))
    return len(chunks)


def _process(corpus: str, document_id: uuid.UUID) -> bool:
    Model = RegulatoryDocument if corpus == "regulatory" else MiningPlan
    with session_scope() as db:
        doc = db.get(Model, document_id)
        if doc is None:
            return False
        doc.processing_status = ProcessingStatus.processing
        doc.processing_error = None
        path, mime = Path(doc.file_path), doc.mime_type
    try:
        result = document_service.extract_text(path, mime)
    except Exception as exc:  # noqa: BLE001
        with session_scope() as db:
            doc = db.get(Model, document_id)
            doc.processing_status = ProcessingStatus.failed
            doc.processing_error = f"Text extraction failed: {exc}"
        return False
    with session_scope() as db:
        doc = db.get(Model, document_id)
        doc.page_count = len(result.pages)
        if result.total_chars < 50:
            doc.processing_status = ProcessingStatus.ocr_required if result.ocr_required_pages else ProcessingStatus.failed
            doc.processing_error = ("Document appears to be scanned and no OCR engine is installed (install Tesseract + "
                                    "`pip install .[ocr]`)." if result.ocr_required_pages else "No extractable text found.")
            return False
        n = _store_pages_and_chunks(db, corpus, document_id, result)
        doc.processing_status = ProcessingStatus.processed
        notes = list(result.warnings)
        if result.ocr_required_pages:
            notes.append(f"Pages without text (OCR unavailable): {result.ocr_required_pages[:30]}")
        doc.processing_error = "; ".join(notes) or None
        log.info("Processed %s %s: %s pages, %s chunks", corpus, document_id, len(result.pages), n)
    return True


def process_mining_plan(plan_id: uuid.UUID) -> None:
    _process("plan", plan_id)


_RULE_ID = re.compile(r"[A-Z][A-Z0-9]*(?:[-_.][A-Z0-9]+)+")


def _assign_codes(db, kb_id: uuid.UUID, sections: list[str | None]) -> list[str]:
    """Keep the document's own rule identifiers (e.g. TEST-R03) when unique; otherwise number as REG-001, ..."""
    taken = set(db.execute(select(RegulatoryProvision.requirement_code).where(RegulatoryProvision.knowledge_base_id == kb_id)).scalars())
    out: list[str] = []
    fallback = iter(_next_codes(db, kb_id, len(sections) + len(taken)))
    for sec in sections:
        code = (sec or "").strip()
        if not (_RULE_ID.fullmatch(code) and len(code) <= 40 and code not in taken):
            code = next(c for c in fallback if c not in taken)
        taken.add(code)
        out.append(code)
    return out


def _next_codes(db, kb_id: uuid.UUID, n: int) -> list[str]:
    existing = db.execute(select(RegulatoryProvision.requirement_code).where(RegulatoryProvision.knowledge_base_id == kb_id)).scalars().all()
    nums = [int(c.split("-")[-1]) for c in existing if c.split("-")[-1].isdigit()]
    start = max(nums, default=0) + 1
    return [f"REG-{i:03d}" for i in range(start, start + n)]


def extract_regulatory_provisions(document_id: uuid.UUID) -> None:
    with session_scope() as db:
        doc = db.get(RegulatoryDocument, document_id)
        if doc is None or doc.processing_status != ProcessingStatus.processed:
            if doc is not None:
                doc.extraction_status = ExtractionStatus.skipped
                doc.extraction_error = "Document was not processed successfully."
            return
        doc.extraction_status = ExtractionStatus.running
        doc.extraction_error = None
        ctx = RegulatoryDocumentContext(title=doc.title, authority=doc.authority, version_label=doc.version_label,
                                        effective_date=doc.effective_date, file_name=doc.file_name)
        kb_id = doc.knowledge_base_id
        pages = {p.page_number: p.text for p in db.execute(
            select(DocumentPage).where(DocumentPage.corpus == "regulatory", DocumentPage.document_id == document_id)).scalars()}
    agent = RegulatoryResearchAgent(get_llm_provider())
    try:
        outcome = call_with_retry(lambda: agent.extract_provisions(ctx, pages))
    except Exception as exc:  # noqa: BLE001
        with session_scope() as db:
            doc = db.get(RegulatoryDocument, document_id)
            doc.extraction_status = ExtractionStatus.failed
            doc.extraction_error = str(exc)[:2000]
        log.error("Provision extraction failed for %s: %s", document_id, exc)
        return
    with session_scope() as db:
        doc = db.get(RegulatoryDocument, document_id)
        # Re-extraction replaces only provisions that are still pending review.
        db.execute(delete(RegulatoryProvision).where(RegulatoryProvision.document_id == document_id,
                                                     RegulatoryProvision.review_status == "pending",
                                                     RegulatoryProvision.source == "llm_extracted"))
        db.flush()
        # Skip provisions already reviewed (approved/rejected) from this document, so re-extraction doesn't duplicate them.
        reviewed = {normalize_text(t) for t in db.execute(select(RegulatoryProvision.exact_text)
                                                          .where(RegulatoryProvision.document_id == document_id)).scalars()}
        fresh = [p for p in outcome.accepted if normalize_text(p.exact_text) not in reviewed]
        codes = _assign_codes(db, kb_id, [p.section for p in fresh])
        for code, p in zip(codes, fresh):
            db.add(RegulatoryProvision(
                document_id=document_id, knowledge_base_id=kb_id, requirement_code=code, title=p.title[:300],
                exact_text=p.exact_text, category=p.category, mandatory=p.mandatory, requirement_type=p.requirement_type,
                parameter_key=p.parameter_key, comparator=p.comparator, threshold_value=p.threshold_value,
                threshold_value_max=p.threshold_value_max, unit=p.unit, required_parameters=p.required_parameters,
                applicability_text=p.applicability_text,
                applicability_condition=p.applicability_condition.model_dump() if p.applicability_condition else None,
                section_ref=p.section, page_number=p.page, effective_date=doc.effective_date,
                ambiguous=p.ambiguous, extraction_confidence=p.confidence, interpretation_notes=p.interpretation_notes,
                source="llm_extracted",
            ))
        doc.extraction_status = ExtractionStatus.completed
        doc.extraction_error = (f"{len(outcome.rejected)} candidate provision(s) rejected during verification: "
                                + "; ".join(f"p{r['page']} {r['title']}: {r['reason']}" for r in outcome.rejected[:10])) if outcome.rejected else None


def ingest_regulatory_document(document_id: uuid.UUID) -> None:
    if _process("regulatory", document_id):
        extract_regulatory_provisions(document_id)
    else:
        with session_scope() as db:
            doc = db.get(RegulatoryDocument, document_id)
            if doc:
                doc.extraction_status = ExtractionStatus.skipped


def run_in_background(fn, *args) -> None:
    threading.Thread(target=fn, args=args, daemon=True, name=f"ingest-{fn.__name__}").start()


def provision_counts(db, document_ids: list[uuid.UUID]) -> dict[uuid.UUID, dict[str, int]]:
    rows = db.execute(
        select(RegulatoryProvision.document_id, RegulatoryProvision.review_status, func.count())
        .where(RegulatoryProvision.document_id.in_(document_ids))
        .group_by(RegulatoryProvision.document_id, RegulatoryProvision.review_status)
    ).all()
    out: dict[uuid.UUID, dict[str, int]] = {d: {"pending": 0, "approved": 0, "rejected": 0} for d in document_ids}
    for doc_id, status, n in rows:
        out[doc_id][status.value] = n
    return out
