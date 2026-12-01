from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import current_user
from app.core.config import get_settings
from app.database.models import AuditLog, EvaluationRun, MiningPlan, Project, RunStatus, User, UserRole
from app.database.session import get_db
from app.llm.provider import get_llm_provider
from app.services.document_service import ocr_available

router = APIRouter(tags=["dashboard"])


@router.get("/dashboard/summary")
def summary(user: User = Depends(current_user), db: Session = Depends(get_db)) -> dict:
    scope_projects = select(Project.id)
    if user.role != UserRole.admin:
        scope_projects = scope_projects.where(Project.owner_id == user.id)
    project_ids = db.execute(scope_projects).scalars().all()

    def count(model, *where):
        return db.execute(select(func.count()).select_from(model).where(*where)).scalar_one()

    runs = (EvaluationRun.project_id.in_(project_ids),)
    q = select(AuditLog)
    if user.role != UserRole.admin:
        q = q.where(AuditLog.actor_id == user.id)
    activity = db.execute(q.order_by(AuditLog.created_at.desc()).limit(10)).scalars().all()
    return {
        "projects": len(project_ids),
        "mining_plans": count(MiningPlan, MiningPlan.project_id.in_(project_ids)),
        "completed_evaluations": count(EvaluationRun, *runs, EvaluationRun.status == RunStatus.completed),
        "pending_evaluations": count(EvaluationRun, *runs, EvaluationRun.status.in_([RunStatus.queued, RunStatus.running])),
        "failed_evaluations": count(EvaluationRun, *runs, EvaluationRun.status == RunStatus.failed),
        "recent_activity": [{"action": a.action, "entity_type": a.entity_type, "entity_id": a.entity_id,
                             "created_at": a.created_at.isoformat()} for a in activity],
    }


@router.get("/system/status")
def system_status(_: User = Depends(current_user)) -> dict:
    llm = get_llm_provider()
    s = get_settings()
    return {"llm_provider": llm.name, "llm_configured": llm.is_configured(), "model": s.gemini_model if llm.is_configured() else None,
            "ocr_available": ocr_available(), "max_upload_mb": s.max_upload_mb, "environment": s.environment}
