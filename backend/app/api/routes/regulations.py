"""Regulatory knowledge base: knowledge bases, regulatory documents, provisions and their human review."""

from __future__ import annotations

import uuid
from datetime import date, datetime, timezone

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import client_ip, current_user, require_reviewer
from app.database.models import (
    ComplianceResultRow,
    DocumentPage,
    KnowledgeBase,
    RegulatoryDocument,
    RegulatoryProvision,
    RegulatoryStatus,
    ReviewStatus,
    User,
)
from app.database.session import get_db
from app.engines import units
from app.engines.parameters import CATALOGUE, get_parameter
from app.schemas.api import (
    KnowledgeBaseCreate,
    KnowledgeBaseOut,
    PageOut,
    ProvisionCreate,
    ProvisionOut,
    ProvisionWrite,
    RegulatoryDocumentOut,
    RegulatoryDocumentUpdate,
    ReviewDecision,
)
from app.services import audit_service, ingestion_service
from app.services.document_service import UploadValidationError, delete_file, sha256_of, validate_and_store

router = APIRouter(prefix="/regulations", tags=["regulatory knowledge base"])


# ---------------------------------------------------------------------------- helpers
def _kb(db: Session, kb_id: uuid.UUID) -> KnowledgeBase:
    kb = db.get(KnowledgeBase, kb_id)
    if kb is None:
        raise HTTPException(404, "Knowledge base not found")
    return kb


def _doc(db: Session, doc_id: uuid.UUID) -> RegulatoryDocument:
    d = db.get(RegulatoryDocument, doc_id)
    if d is None:
        raise HTTPException(404, "Regulatory document not found")
    return d


def _prov(db: Session, prov_id: uuid.UUID) -> RegulatoryProvision:
    p = db.get(RegulatoryProvision, prov_id)
    if p is None:
        raise HTTPException(404, "Provision not found")
    return p


def _snapshot(p: RegulatoryProvision) -> dict:
    return ProvisionOut.model_validate(p).model_dump(mode="json", exclude={"document_title"})


def _prov_out(p: RegulatoryProvision) -> ProvisionOut:
    out = ProvisionOut.model_validate(p)
    out.document_title = p.document.title if p.document else None
    return out


def validate_structure(body: ProvisionWrite) -> None:
    """Structured checks must be machine-evaluable; otherwise the provision must be qualitative."""
    if body.requirement_type == "qualitative":
        return
    if body.requirement_type == "completeness_check":
        groups = [g for g in (body.required_parameters or []) if g]
        unknown = sorted({k for g in groups for k in g if get_parameter(k) is None})
        if not groups:
            raise HTTPException(422, "completeness_check requires required_parameters, e.g. [[\"annual_production_capacity\"]]")
        if unknown:
            raise HTTPException(422, f"Unknown parameter keys: {', '.join(unknown)}")
        return
    param = get_parameter(body.parameter_key)
    if param is None:
        raise HTTPException(422, f"parameter_key must be one of the catalogue keys for {body.requirement_type}")
    if body.requirement_type == "boolean_requirement":
        if param.value_type != "boolean":
            raise HTTPException(422, f"{param.key} is not a boolean parameter")
        return
    if param.value_type != "number":
        raise HTTPException(422, f"{param.key} is not a numeric parameter")
    if body.comparator in (None, "is_true") or body.threshold_value is None:
        raise HTTPException(422, "numeric_threshold requires a comparator and threshold_value")
    if body.comparator == "between" and body.threshold_value_max is None:
        raise HTTPException(422, "between requires threshold_value_max")
    try:
        if param.dimension == "currency":
            units.parse_currency_unit(body.unit or "")
        elif body.unit or param.dimension not in ("percent", "count"):
            units.to_canonical(1.0, body.unit or "", param.dimension)
    except units.UnitError as exc:
        raise HTTPException(422, f"Unit problem: {exc}") from None


# ---------------------------------------------------------------------------- catalogue
@router.get("/parameters")
def parameter_catalogue(_: User = Depends(current_user)) -> list[dict]:
    return [{"key": p.key, "label": p.label, "dimension": p.dimension, "value_type": p.value_type,
             "category": p.category, "canonical_unit": units.CANONICAL[p.dimension]} for p in CATALOGUE.values()]


# ---------------------------------------------------------------------------- knowledge bases
@router.get("/knowledge-bases", response_model=list[KnowledgeBaseOut])
def list_kbs(_: User = Depends(current_user), db: Session = Depends(get_db)) -> list[KnowledgeBaseOut]:
    out = []
    for kb in db.execute(select(KnowledgeBase).order_by(KnowledgeBase.name)).scalars():
        o = KnowledgeBaseOut.model_validate(kb)
        o.document_count = db.execute(select(func.count()).select_from(RegulatoryDocument).where(RegulatoryDocument.knowledge_base_id == kb.id)).scalar_one()
        counts = dict(db.execute(select(RegulatoryProvision.review_status, func.count()).where(RegulatoryProvision.knowledge_base_id == kb.id)
                                 .group_by(RegulatoryProvision.review_status)).all())
        o.approved_provisions = counts.get(ReviewStatus.approved, 0)
        o.pending_provisions = counts.get(ReviewStatus.pending, 0)
        out.append(o)
    return out


@router.post("/knowledge-bases", response_model=KnowledgeBaseOut, status_code=201)
def create_kb(body: KnowledgeBaseCreate, request: Request, user: User = Depends(require_reviewer), db: Session = Depends(get_db)):
    if db.execute(select(KnowledgeBase).where(KnowledgeBase.name == body.name.strip())).scalar_one_or_none():
        raise HTTPException(409, "A knowledge base with this name already exists")
    kb = KnowledgeBase(name=body.name.strip(), description=body.description, jurisdiction=body.jurisdiction, is_test=body.is_test,
                       created_by=user.id)
    db.add(kb)
    db.flush()
    audit_service.record(db, actor_id=user.id, action="kb.create", entity_type="knowledge_base", entity_id=kb.id,
                         after=body.model_dump(), ip=client_ip(request))
    db.commit()
    return KnowledgeBaseOut.model_validate(kb)


# ---------------------------------------------------------------------------- documents
def _doc_out(db: Session, docs: list[RegulatoryDocument]) -> list[RegulatoryDocumentOut]:
    counts = ingestion_service.provision_counts(db, [d.id for d in docs]) if docs else {}
    out = []
    for d in docs:
        o = RegulatoryDocumentOut.model_validate(d)
        o.provision_counts = counts.get(d.id, {})
        out.append(o)
    return out


@router.get("/knowledge-bases/{kb_id}/documents", response_model=list[RegulatoryDocumentOut])
def list_documents(kb_id: uuid.UUID, _: User = Depends(current_user), db: Session = Depends(get_db)):
    _kb(db, kb_id)
    docs = list(db.execute(select(RegulatoryDocument).where(RegulatoryDocument.knowledge_base_id == kb_id)
                           .order_by(RegulatoryDocument.created_at.desc())).scalars())
    return _doc_out(db, docs)


@router.post("/knowledge-bases/{kb_id}/documents", response_model=RegulatoryDocumentOut, status_code=201)
async def upload_document(
    kb_id: uuid.UUID,
    request: Request,
    file: UploadFile = File(...),
    title: str = Form(...),
    authority: str = Form(default=""),
    document_type: str = Form(default="regulation"),
    version_label: str = Form(default=""),
    effective_date: date | None = Form(default=None),
    supersedes_document_id: uuid.UUID | None = Form(default=None),
    user: User = Depends(require_reviewer),
    db: Session = Depends(get_db),
):
    _kb(db, kb_id)
    data = await file.read()
    digest = sha256_of(data)
    dup = db.execute(select(RegulatoryDocument).where(RegulatoryDocument.knowledge_base_id == kb_id,
                                                      RegulatoryDocument.sha256 == digest)).scalar_one_or_none()
    if dup:
        raise HTTPException(409, f"This document is already in the knowledge base as '{dup.title}'.")
    if supersedes_document_id:
        old = _doc(db, supersedes_document_id)
        if old.knowledge_base_id != kb_id:
            raise HTTPException(422, "Superseded document must belong to the same knowledge base")
    try:
        stored = validate_and_store(file.filename or "regulation", data, f"regulations/{kb_id}")
    except UploadValidationError as exc:
        raise HTTPException(422, str(exc)) from None
    doc = RegulatoryDocument(
        knowledge_base_id=kb_id, title=title.strip()[:300], authority=authority[:300], document_type=document_type[:40],
        version_label=version_label[:80], effective_date=effective_date, supersedes_document_id=supersedes_document_id,
        file_name=stored.file_name, file_path=str(stored.path), mime_type=stored.mime_type, file_size=stored.size,
        sha256=stored.sha256, uploaded_by=user.id,
    )
    db.add(doc)
    db.flush()
    audit_service.record(db, actor_id=user.id, action="regdoc.upload", entity_type="regulatory_document", entity_id=doc.id,
                         after={"title": doc.title, "file": stored.file_name, "sha256": stored.sha256}, ip=client_ip(request))
    db.commit()
    ingestion_service.run_in_background(ingestion_service.ingest_regulatory_document, doc.id)
    return _doc_out(db, [doc])[0]


@router.get("/documents/{doc_id}", response_model=RegulatoryDocumentOut)
def get_document(doc_id: uuid.UUID, _: User = Depends(current_user), db: Session = Depends(get_db)):
    return _doc_out(db, [_doc(db, doc_id)])[0]


@router.patch("/documents/{doc_id}", response_model=RegulatoryDocumentOut)
def update_document(doc_id: uuid.UUID, body: RegulatoryDocumentUpdate, request: Request, user: User = Depends(require_reviewer),
                    db: Session = Depends(get_db)):
    d = _doc(db, doc_id)
    before = RegulatoryDocumentOut.model_validate(d).model_dump(mode="json", include=set(body.model_fields_set))
    for k, v in body.model_dump(exclude_unset=True).items():
        setattr(d, k, RegulatoryStatus(v) if k == "status" and v else v)
    if body.supersedes_document_id:
        old = _doc(db, body.supersedes_document_id)
        if old.id == d.id or old.knowledge_base_id != d.knowledge_base_id:
            raise HTTPException(422, "Invalid superseded document")
        old.status = RegulatoryStatus.superseded
    audit_service.record(db, actor_id=user.id, action="regdoc.update", entity_type="regulatory_document", entity_id=d.id,
                         before=before, after=body.model_dump(mode="json", exclude_unset=True), ip=client_ip(request))
    db.commit()
    return _doc_out(db, [d])[0]


@router.post("/documents/{doc_id}/reextract", response_model=RegulatoryDocumentOut)
def reextract(doc_id: uuid.UUID, request: Request, user: User = Depends(require_reviewer), db: Session = Depends(get_db)):
    d = _doc(db, doc_id)
    audit_service.record(db, actor_id=user.id, action="regdoc.reextract", entity_type="regulatory_document", entity_id=d.id, ip=client_ip(request))
    db.commit()
    ingestion_service.run_in_background(ingestion_service.ingest_regulatory_document, d.id)
    return _doc_out(db, [d])[0]


@router.get("/documents/{doc_id}/pages", response_model=list[PageOut])
def document_pages(doc_id: uuid.UUID, page: int | None = None, _: User = Depends(current_user), db: Session = Depends(get_db)):
    _doc(db, doc_id)
    q = select(DocumentPage).where(DocumentPage.corpus == "regulatory", DocumentPage.document_id == doc_id)
    if page is not None:
        q = q.where(DocumentPage.page_number == page)
    return [PageOut(page_number=p.page_number, text=p.text, ocr=p.ocr) for p in db.execute(q.order_by(DocumentPage.page_number)).scalars()]


@router.get("/documents/{doc_id}/file")
def document_file(doc_id: uuid.UUID, _: User = Depends(current_user), db: Session = Depends(get_db)):
    d = _doc(db, doc_id)
    return FileResponse(d.file_path, media_type=d.mime_type, filename=d.file_name)


@router.delete("/documents/{doc_id}", status_code=204)
def delete_document(doc_id: uuid.UUID, request: Request, user: User = Depends(require_reviewer), db: Session = Depends(get_db)) -> None:
    d = _doc(db, doc_id)
    used = db.execute(select(ComplianceResultRow.id).join(RegulatoryProvision, ComplianceResultRow.provision_id == RegulatoryProvision.id)
                      .where(RegulatoryProvision.document_id == doc_id).limit(1)).scalar_one_or_none()
    if used:
        raise HTTPException(409, "Provisions from this document were used in evaluations. Mark the document as superseded or repealed instead.")
    audit_service.record(db, actor_id=user.id, action="regdoc.delete", entity_type="regulatory_document", entity_id=d.id,
                         before={"title": d.title}, ip=client_ip(request))
    db.execute(DocumentPage.__table__.delete().where(DocumentPage.corpus == "regulatory", DocumentPage.document_id == doc_id))
    path = d.file_path
    db.delete(d)
    db.commit()
    delete_file(path)


# ---------------------------------------------------------------------------- provisions
@router.get("/knowledge-bases/{kb_id}/provisions", response_model=list[ProvisionOut])
def list_provisions(
    kb_id: uuid.UUID,
    review_status: str | None = None,
    category: str | None = None,
    document_id: uuid.UUID | None = None,
    ambiguous: bool | None = None,
    q: str | None = None,
    _: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    _kb(db, kb_id)
    stmt = select(RegulatoryProvision).where(RegulatoryProvision.knowledge_base_id == kb_id)
    if review_status:
        stmt = stmt.where(RegulatoryProvision.review_status == ReviewStatus(review_status))
    if category:
        stmt = stmt.where(RegulatoryProvision.category == category)
    if document_id:
        stmt = stmt.where(RegulatoryProvision.document_id == document_id)
    if ambiguous is not None:
        stmt = stmt.where(RegulatoryProvision.ambiguous == ambiguous)
    if q:
        like = f"%{q}%"
        stmt = stmt.where(RegulatoryProvision.title.ilike(like) | RegulatoryProvision.exact_text.ilike(like) | RegulatoryProvision.requirement_code.ilike(like))
    return [_prov_out(p) for p in db.execute(stmt.order_by(RegulatoryProvision.requirement_code)).scalars()]


@router.post("/knowledge-bases/{kb_id}/provisions", response_model=ProvisionOut, status_code=201)
def create_provision(kb_id: uuid.UUID, body: ProvisionCreate, request: Request, user: User = Depends(require_reviewer), db: Session = Depends(get_db)):
    """Manual provision authoring. Still requires a source document and approval."""
    _kb(db, kb_id)
    d = _doc(db, body.document_id)
    if d.knowledge_base_id != kb_id:
        raise HTTPException(422, "Source document must belong to this knowledge base")
    validate_structure(body)
    code = ingestion_service._assign_codes(db, kb_id, [body.section_ref])[0]
    data = body.model_dump(exclude={"document_id", "applicability_condition", "status"})
    p = RegulatoryProvision(**data, document_id=d.id, knowledge_base_id=kb_id, requirement_code=code, source="manual",
                            status=RegulatoryStatus(body.status),
                            applicability_condition=body.applicability_condition.model_dump() if body.applicability_condition else None)
    db.add(p)
    db.flush()
    audit_service.record(db, actor_id=user.id, action="provision.create", entity_type="provision", entity_id=p.id,
                         after=_snapshot(p), ip=client_ip(request))
    db.commit()
    return _prov_out(p)


@router.get("/provisions/{prov_id}", response_model=ProvisionOut)
def get_provision(prov_id: uuid.UUID, _: User = Depends(current_user), db: Session = Depends(get_db)):
    return _prov_out(_prov(db, prov_id))


@router.put("/provisions/{prov_id}", response_model=ProvisionOut)
def update_provision(prov_id: uuid.UUID, body: ProvisionWrite, request: Request, user: User = Depends(require_reviewer), db: Session = Depends(get_db)):
    p = _prov(db, prov_id)
    validate_structure(body)
    before = _snapshot(p)
    data = body.model_dump(exclude={"applicability_condition", "status"})
    for k, v in data.items():
        setattr(p, k, v)
    p.status = RegulatoryStatus(body.status)
    p.applicability_condition = body.applicability_condition.model_dump() if body.applicability_condition else None
    p.version += 1
    p.review_status = ReviewStatus.pending  # every edit must be re-approved
    p.reviewed_by = None
    p.reviewed_at = None
    audit_service.record(db, actor_id=user.id, action="provision.update", entity_type="provision", entity_id=p.id,
                         before=before, after=_snapshot(p), ip=client_ip(request))
    db.commit()
    return _prov_out(p)


def _review(db: Session, prov_id: uuid.UUID, user: User, decision: ReviewStatus, notes: str, request: Request) -> ProvisionOut:
    p = _prov(db, prov_id)
    before = _snapshot(p)
    p.review_status = decision
    p.reviewed_by = user.id
    p.reviewed_at = datetime.now(timezone.utc)
    p.review_notes = notes or None
    if decision == ReviewStatus.approved and p.supersedes_provision_id:
        old = db.get(RegulatoryProvision, p.supersedes_provision_id)
        if old:
            old.status = RegulatoryStatus.superseded
    audit_service.record(db, actor_id=user.id, action=f"provision.{decision.value}", entity_type="provision", entity_id=p.id,
                         before=before, after=_snapshot(p), ip=client_ip(request))
    db.commit()
    return _prov_out(p)


@router.post("/provisions/{prov_id}/approve", response_model=ProvisionOut)
def approve_provision(prov_id: uuid.UUID, body: ReviewDecision, request: Request, user: User = Depends(require_reviewer), db: Session = Depends(get_db)):
    return _review(db, prov_id, user, ReviewStatus.approved, body.notes, request)


@router.post("/provisions/{prov_id}/reject", response_model=ProvisionOut)
def reject_provision(prov_id: uuid.UUID, body: ReviewDecision, request: Request, user: User = Depends(require_reviewer), db: Session = Depends(get_db)):
    return _review(db, prov_id, user, ReviewStatus.rejected, body.notes, request)
