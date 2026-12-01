"""Database tools used by the Regulatory Research Agent."""

from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.regulatory_research import ProvisionCandidate
from app.agents.schemas.regulatory import ApplicabilityCondition, ProvisionRecord
from app.database.models import RegulatoryDocument, RegulatoryProvision, RegulatoryStatus


def provision_to_record(p: RegulatoryProvision, document_title: str) -> ProvisionRecord:
    return ProvisionRecord(
        id=str(p.id),
        requirement_code=p.requirement_code,
        title=p.title,
        exact_text=p.exact_text,
        category=p.category,
        mandatory=p.mandatory,
        requirement_type=p.requirement_type,  # type: ignore[arg-type]
        parameter_key=p.parameter_key,
        comparator=p.comparator,  # type: ignore[arg-type]
        threshold_value=p.threshold_value,
        threshold_value_max=p.threshold_value_max,
        unit=p.unit,
        required_parameters=p.required_parameters,
        applicability_text=p.applicability_text,
        applicability_condition=ApplicabilityCondition.model_validate(p.applicability_condition) if p.applicability_condition else None,
        document_id=str(p.document_id),
        document_title=document_title,
        section_ref=p.section_ref,
        page_number=p.page_number,
        effective_date=p.effective_date,
        version=p.version,
    )


def load_provision_candidates(db: Session, knowledge_base_id: uuid.UUID) -> list[ProvisionCandidate]:
    rows = db.execute(
        select(RegulatoryProvision, RegulatoryDocument.title, RegulatoryDocument.status, RegulatoryDocument.effective_date)
        .join(RegulatoryDocument, RegulatoryProvision.document_id == RegulatoryDocument.id)
        .where(RegulatoryProvision.knowledge_base_id == knowledge_base_id)
    ).all()
    superseded_ids = {
        r.supersedes_provision_id for r, *_ in rows
        if r.supersedes_provision_id and r.review_status.value == "approved"
    }
    out = []
    for prov, title, doc_status, doc_effective in rows:
        rec = provision_to_record(prov, title)
        if rec.effective_date is None and doc_effective is not None:
            rec.effective_date = doc_effective
        status = prov.status.value if doc_status == RegulatoryStatus.active else doc_status.value
        out.append(ProvisionCandidate(record=rec, review_status=prov.review_status.value, status=status,
                                      superseded=prov.id in superseded_ids))
    return out
