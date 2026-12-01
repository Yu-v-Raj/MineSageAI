"""Mining plan documents (project-scoped). Regulatory documents live under /regulations."""

from __future__ import annotations

import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import client_ip, current_user, get_project_for_user
from app.database.models import DocumentPage, EvaluationRunPlan, MiningPlan, User
from app.database.session import get_db
from app.schemas.api import MiningPlanOut, PageOut
from app.services import audit_service, ingestion_service
from app.services.document_service import UploadValidationError, delete_file, sha256_of, validate_and_store

router = APIRouter(tags=["mining plans"])


def _plan_for_user(db: Session, plan_id: uuid.UUID, user: User) -> MiningPlan:
    plan = db.get(MiningPlan, plan_id)
    if plan is None:
        raise HTTPException(404, "Mining plan not found")
    get_project_for_user(db, plan.project_id, user)
    return plan


@router.get("/projects/{project_id}/plans", response_model=list[MiningPlanOut])
def list_plans(project_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_db)):
    get_project_for_user(db, project_id, user)
    return list(db.execute(select(MiningPlan).where(MiningPlan.project_id == project_id).order_by(MiningPlan.created_at)).scalars())


@router.post("/projects/{project_id}/plans", response_model=MiningPlanOut, status_code=201)
async def upload_plan(
    project_id: uuid.UUID,
    request: Request,
    file: UploadFile = File(...),
    name: str = Form(default=""),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    get_project_for_user(db, project_id, user)
    data = await file.read()
    digest = sha256_of(data)
    dup = db.execute(select(MiningPlan).where(MiningPlan.project_id == project_id, MiningPlan.sha256 == digest)).scalar_one_or_none()
    if dup:
        raise HTTPException(409, f"This document was already uploaded to the project as '{dup.name}'.")
    try:
        stored = validate_and_store(file.filename or "plan", data, f"plans/{project_id}")
    except UploadValidationError as exc:
        raise HTTPException(422, str(exc)) from None
    plan = MiningPlan(project_id=project_id, name=(name.strip() or Path(stored.file_name).stem)[:200], file_name=stored.file_name,
                      file_path=str(stored.path), mime_type=stored.mime_type, file_size=stored.size, sha256=stored.sha256,
                      uploaded_by=user.id)
    db.add(plan)
    db.flush()
    audit_service.record(db, actor_id=user.id, action="plan.upload", entity_type="mining_plan", entity_id=plan.id,
                         after={"file": stored.file_name, "sha256": stored.sha256}, ip=client_ip(request))
    db.commit()
    ingestion_service.run_in_background(ingestion_service.process_mining_plan, plan.id)
    return plan


@router.get("/plans/{plan_id}", response_model=MiningPlanOut)
def get_plan(plan_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return _plan_for_user(db, plan_id, user)


@router.post("/plans/{plan_id}/reprocess", response_model=MiningPlanOut)
def reprocess_plan(plan_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_db)):
    plan = _plan_for_user(db, plan_id, user)
    ingestion_service.run_in_background(ingestion_service.process_mining_plan, plan.id)
    return plan


@router.get("/plans/{plan_id}/pages", response_model=list[PageOut])
def plan_pages(plan_id: uuid.UUID, page: int | None = None, user: User = Depends(current_user), db: Session = Depends(get_db)):
    _plan_for_user(db, plan_id, user)
    q = select(DocumentPage).where(DocumentPage.corpus == "plan", DocumentPage.document_id == plan_id)
    if page is not None:
        q = q.where(DocumentPage.page_number == page)
    return [PageOut(page_number=p.page_number, text=p.text, ocr=p.ocr) for p in db.execute(q.order_by(DocumentPage.page_number)).scalars()]


@router.get("/plans/{plan_id}/file")
def plan_file(plan_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_db)):
    plan = _plan_for_user(db, plan_id, user)
    return FileResponse(plan.file_path, media_type=plan.mime_type, filename=plan.file_name)


@router.delete("/plans/{plan_id}", status_code=204)
def delete_plan(plan_id: uuid.UUID, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)) -> None:
    plan = _plan_for_user(db, plan_id, user)
    used = db.execute(select(EvaluationRunPlan).where(EvaluationRunPlan.plan_id == plan_id).limit(1)).scalar_one_or_none()
    if used:
        raise HTTPException(409, "This plan is part of an evaluation history and cannot be deleted. Delete the project to remove it.")
    audit_service.record(db, actor_id=user.id, action="plan.delete", entity_type="mining_plan", entity_id=plan.id,
                         before={"file": plan.file_name}, ip=client_ip(request))
    db.execute(DocumentPage.__table__.delete().where(DocumentPage.corpus == "plan", DocumentPage.document_id == plan_id))
    path = plan.file_path
    db.delete(plan)
    db.commit()
    delete_file(path)
