"""Load a guidelines PDF as an approved knowledge base (idempotent).

    cd backend && .venv/bin/python -m scripts.load_guidelines [path.pdf] [--name "KB name"] [--not-test]

Defaults to the MineSage Synthetic Test Criteria sheet, flagged as a synthetic test knowledge base.
Uses the configured LLM (Gemini) for provision extraction, then approves every extracted provision.
"""

from __future__ import annotations

import argparse
import sys
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import select

from app.database.models import KnowledgeBase, RegulatoryDocument, RegulatoryProvision, ReviewStatus
from app.database.session import session_scope
from app.services import ingestion_service
from app.services.document_service import sha256_of, validate_and_store

DEFAULT = Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "data" / "MineSage_Synthetic_Test_Criteria.pdf"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("pdf", nargs="?", default=str(DEFAULT))
    ap.add_argument("--name", default="MineSage Synthetic Test Criteria")
    ap.add_argument("--not-test", action="store_true", help="Do not flag the knowledge base as a synthetic test")
    args = ap.parse_args()
    path = Path(args.pdf)
    data = path.read_bytes()

    with session_scope() as db:
        kb = db.execute(select(KnowledgeBase).where(KnowledgeBase.name == args.name)).scalar_one_or_none()
        if kb is None:
            kb = KnowledgeBase(name=args.name, jurisdiction="Test only" if not args.not_test else "",
                               description="Guidelines loaded from " + path.name, is_test=not args.not_test)
            db.add(kb)
            db.flush()
        doc = db.execute(select(RegulatoryDocument).where(RegulatoryDocument.knowledge_base_id == kb.id,
                                                          RegulatoryDocument.sha256 == sha256_of(data))).scalar_one_or_none()
        if doc is None:
            stored = validate_and_store(path.name, data, f"regulations/{kb.id}")
            doc = RegulatoryDocument(knowledge_base_id=kb.id, title=path.stem.replace("_", " "), authority="MineSage test team",
                                     file_name=stored.file_name, file_path=str(stored.path), mime_type=stored.mime_type,
                                     file_size=stored.size, sha256=stored.sha256)
            db.add(doc)
            db.flush()
        doc_id, kb_id = doc.id, kb.id

    with session_scope() as db:
        has = db.execute(select(RegulatoryProvision.id).where(RegulatoryProvision.document_id == doc_id)).first()
    if not has:
        ingestion_service.ingest_regulatory_document(doc_id)

    with session_scope() as db:
        doc = db.get(RegulatoryDocument, doc_id)
        if doc.extraction_status.value == "failed":
            sys.exit(f"Extraction failed: {doc.extraction_error}")
        provs = db.execute(select(RegulatoryProvision).where(RegulatoryProvision.document_id == doc_id)
                           .order_by(RegulatoryProvision.requirement_code)).scalars().all()
        for p in provs:
            if p.review_status != ReviewStatus.approved:
                p.review_status = ReviewStatus.approved
                p.reviewed_at = datetime.now(timezone.utc)
                p.review_notes = "Approved on load as the configured guidelines"
            print(f"{p.requirement_code:10} {p.requirement_type:19} {p.parameter_key or ''} {p.comparator or ''} "
                  f"{p.threshold_value if p.threshold_value is not None else ''} {p.unit or ''} {p.required_parameters or ''}")
    print(f"Knowledge base {kb_id}: {len(provs)} approved provision(s).")


if __name__ == "__main__":
    main()
