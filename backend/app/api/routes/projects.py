from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import client_ip, current_user, get_project_for_user
from app.database.models import EvaluationRun, MiningPlan, Project, User, UserRole
from app.database.session import get_db
from app.schemas.api import ProjectCreate, ProjectOut
from app.services import audit_service
from app.services.document_service import delete_file

router = APIRouter(prefix="/projects", tags=["projects"])


def _out(db: Session, p: Project) -> ProjectOut:
    out = ProjectOut.model_validate(p)
    out.plan_count = db.execute(select(func.count()).select_from(MiningPlan).where(MiningPlan.project_id == p.id)).scalar_one()
    out.evaluation_count = db.execute(select(func.count()).select_from(EvaluationRun).where(EvaluationRun.project_id == p.id)).scalar_one()
    return out


@router.get("", response_model=list[ProjectOut])
def list_projects(user: User = Depends(current_user), db: Session = Depends(get_db)) -> list[ProjectOut]:
    q = select(Project).order_by(Project.created_at.desc())
    if user.role != UserRole.admin:
        q = q.where(Project.owner_id == user.id)
    return [_out(db, p) for p in db.execute(q).scalars()]


@router.post("", response_model=ProjectOut, status_code=201)
def create_project(body: ProjectCreate, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)) -> ProjectOut:
    p = Project(owner_id=user.id, name=body.name.strip(), description=body.description)
    db.add(p)
    db.flush()
    audit_service.record(db, actor_id=user.id, action="project.create", entity_type="project", entity_id=p.id,
                         after=body.model_dump(), ip=client_ip(request))
    db.commit()
    return _out(db, p)


@router.get("/{project_id}", response_model=ProjectOut)
def get_project(project_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_db)) -> ProjectOut:
    return _out(db, get_project_for_user(db, project_id, user))


@router.patch("/{project_id}", response_model=ProjectOut)
def update_project(project_id: uuid.UUID, body: ProjectCreate, request: Request, user: User = Depends(current_user),
                   db: Session = Depends(get_db)) -> ProjectOut:
    p = get_project_for_user(db, project_id, user)
    before = {"name": p.name, "description": p.description}
    p.name, p.description = body.name.strip(), body.description
    audit_service.record(db, actor_id=user.id, action="project.update", entity_type="project", entity_id=p.id,
                         before=before, after=body.model_dump(), ip=client_ip(request))
    db.commit()
    return _out(db, p)


@router.delete("/{project_id}", status_code=204)
def delete_project(project_id: uuid.UUID, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)) -> None:
    p = get_project_for_user(db, project_id, user)
    files = [pl.file_path for pl in p.plans]
    audit_service.record(db, actor_id=user.id, action="project.delete", entity_type="project", entity_id=p.id,
                         before={"name": p.name}, ip=client_ip(request))
    db.delete(p)
    db.commit()
    for f in files:
        delete_file(f)
