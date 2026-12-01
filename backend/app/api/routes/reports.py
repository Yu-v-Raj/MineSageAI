from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import client_ip, current_user, get_run_for_user
from app.database.models import Report, RunStatus, User
from app.database.session import get_db
from app.services import audit_service, evaluation_service, report_service

router = APIRouter(prefix="/evaluations", tags=["reports"])


@router.post("/{run_id}/report")
def generate_report(run_id: uuid.UUID, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)) -> dict:
    run = get_run_for_user(db, run_id, user)
    if run.status not in (RunStatus.completed, RunStatus.failed):
        raise HTTPException(409, "Report available once the evaluation has finished")
    path = report_service.build_pdf(evaluation_service.results(db, run), user.email)
    rep = Report(evaluation_run_id=run.id, file_path=str(path), file_size=path.stat().st_size, generated_by=user.id)
    db.add(rep)
    db.flush()
    audit_service.record(db, actor_id=user.id, action="report.generate", entity_type="evaluation_run", entity_id=run.id, ip=client_ip(request))
    db.commit()
    return {"id": str(rep.id), "created_at": rep.created_at.isoformat(), "file_size": rep.file_size}


@router.get("/{run_id}/reports")
def list_reports(run_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_db)) -> list[dict]:
    get_run_for_user(db, run_id, user)
    return [{"id": str(r.id), "created_at": r.created_at.isoformat(), "file_size": r.file_size}
            for r in db.execute(select(Report).where(Report.evaluation_run_id == run_id).order_by(Report.created_at.desc())).scalars()]


@router.get("/{run_id}/reports/{report_id}/download")
def download_report(run_id: uuid.UUID, report_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_db)):
    run = get_run_for_user(db, run_id, user)
    rep = db.get(Report, report_id)
    if rep is None or rep.evaluation_run_id != run.id:
        raise HTTPException(404, "Report not found")
    return FileResponse(rep.file_path, media_type="application/pdf", filename=f"MineSage-{run.name[:40] or 'evaluation'}.pdf")
