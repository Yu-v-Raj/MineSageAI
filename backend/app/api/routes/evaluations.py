from __future__ import annotations

import json
import time
import uuid
from collections.abc import Iterator

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import client_ip, current_user, get_project_for_user, get_run_for_user
from app.database.models import (
    AgentExecution,
    EvaluationRun,
    EvaluationRunPlan,
    KnowledgeBase,
    MiningPlan,
    ProcessingStatus,
    Project,
    RecommendationRow,
    RegulatoryProvision,
    ReviewStatus,
    RunStatus,
    User,
    UserRole,
    WorkflowEvent,
)
from app.database.session import SessionLocal, get_db
from app.schemas.api import AgentExecutionOut, EvaluationCreate, EvaluationOut, WorkflowEventOut
from app.services import audit_service, evaluation_service
from app.workflows import runner

router = APIRouter(prefix="/evaluations", tags=["evaluations"])


@router.post("", response_model=EvaluationOut, status_code=201)
def create_evaluation(body: EvaluationCreate, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    get_project_for_user(db, body.project_id, user)
    if db.get(KnowledgeBase, body.knowledge_base_id) is None:
        raise HTTPException(404, "Knowledge base not found")
    approved = db.execute(select(func.count()).select_from(RegulatoryProvision).where(
        RegulatoryProvision.knowledge_base_id == body.knowledge_base_id, RegulatoryProvision.review_status == ReviewStatus.approved)).scalar_one()
    if approved == 0:
        raise HTTPException(422, "The selected knowledge base has no approved provisions. Review and approve provisions first.")
    plan_ids = list(dict.fromkeys(body.plan_ids))
    plans = db.execute(select(MiningPlan).where(MiningPlan.id.in_(plan_ids))).scalars().all()
    if len(plans) != len(plan_ids) or any(p.project_id != body.project_id for p in plans):
        raise HTTPException(422, "All plans must exist and belong to the selected project")
    not_ready = [p.name for p in plans if p.processing_status != ProcessingStatus.processed]
    if not_ready:
        raise HTTPException(422, f"Plans not yet processed: {', '.join(not_ready)}")
    run = EvaluationRun(project_id=body.project_id, knowledge_base_id=body.knowledge_base_id, created_by=user.id,
                        name=body.name or f"Evaluation of {len(plans)} plan(s)", preferences=body.preferences.model_dump(mode="json"))
    db.add(run)
    db.flush()
    for pid in plan_ids:
        db.add(EvaluationRunPlan(evaluation_run_id=run.id, plan_id=pid))
    audit_service.record(db, actor_id=user.id, action="evaluation.start", entity_type="evaluation_run", entity_id=run.id,
                         after={"plans": [str(p) for p in plan_ids], "kb": str(body.knowledge_base_id)}, ip=client_ip(request))
    db.commit()
    runner.start_background(str(run.id))
    return evaluation_service.run_out(db, run)


@router.get("", response_model=list[EvaluationOut])
def list_evaluations(project_id: uuid.UUID | None = None, limit: int = 100, user: User = Depends(current_user), db: Session = Depends(get_db)):
    q = select(EvaluationRun).join(Project, EvaluationRun.project_id == Project.id).order_by(EvaluationRun.created_at.desc()).limit(min(limit, 500))
    if user.role != UserRole.admin:
        q = q.where(Project.owner_id == user.id)
    if project_id:
        q = q.where(EvaluationRun.project_id == project_id)
    return [evaluation_service.run_out(db, r) for r in db.execute(q).scalars()]


@router.get("/{run_id}", response_model=EvaluationOut)
def get_evaluation(run_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return evaluation_service.run_out(db, get_run_for_user(db, run_id, user))


@router.get("/{run_id}/results")
def get_results(run_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_db)) -> dict:
    return evaluation_service.results(db, get_run_for_user(db, run_id, user))


@router.get("/{run_id}/agents", response_model=list[AgentExecutionOut])
def get_agents(run_id: uuid.UUID, include_output: bool = False, user: User = Depends(current_user), db: Session = Depends(get_db)):
    get_run_for_user(db, run_id, user)
    rows = db.execute(select(AgentExecution).where(AgentExecution.evaluation_run_id == run_id).order_by(AgentExecution.created_at)).scalars()
    out = []
    for r in rows:
        o = AgentExecutionOut.model_validate(r)
        if not include_output:
            o.output = None
        out.append(o)
    return out


@router.get("/{run_id}/agents/{execution_id}", response_model=AgentExecutionOut)
def get_agent_execution(run_id: uuid.UUID, execution_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_db)):
    get_run_for_user(db, run_id, user)
    ex = db.get(AgentExecution, execution_id)
    if ex is None or ex.evaluation_run_id != run_id:
        raise HTTPException(404, "Execution not found")
    return ex


@router.get("/{run_id}/events/history", response_model=list[WorkflowEventOut])
def event_history(run_id: uuid.UUID, after: int = 0, user: User = Depends(current_user), db: Session = Depends(get_db)):
    get_run_for_user(db, run_id, user)
    return list(db.execute(select(WorkflowEvent).where(WorkflowEvent.evaluation_run_id == run_id, WorkflowEvent.seq > after)
                           .order_by(WorkflowEvent.seq)).scalars())


@router.get("/{run_id}/events")
def stream_events(run_id: uuid.UUID, request: Request, after: int = 0, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Server-Sent Events backed by the workflow_events table. Every event is a real backend event."""
    get_run_for_user(db, run_id, user)

    def gen() -> Iterator[str]:
        last = after
        idle = 0
        yield "retry: 3000\n\n"
        while True:
            with SessionLocal() as s:
                events = s.execute(select(WorkflowEvent).where(WorkflowEvent.evaluation_run_id == run_id, WorkflowEvent.seq > last)
                                   .order_by(WorkflowEvent.seq).limit(200)).scalars().all()
                status = s.execute(select(EvaluationRun.status).where(EvaluationRun.id == run_id)).scalar_one()
            for e in events:
                last = e.seq
                data = WorkflowEventOut.model_validate(e).model_dump(mode="json")
                yield f"id: {e.seq}\nevent: {e.event_type}\ndata: {json.dumps(data)}\n\n"
            if not events and status in (RunStatus.completed, RunStatus.failed, RunStatus.cancelled):
                yield f"event: end\ndata: {json.dumps({'status': status.value})}\n\n"
                return
            idle = 0 if events else idle + 1
            if idle and idle % 15 == 0:
                yield ": keep-alive\n\n"
            time.sleep(1.0)

    return StreamingResponse(gen(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@router.post("/{run_id}/resume", response_model=EvaluationOut)
def resume(run_id: uuid.UUID, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    run = get_run_for_user(db, run_id, user)
    if run.status == RunStatus.completed:
        raise HTTPException(409, "Evaluation already completed")
    if runner.is_active(str(run.id)):
        raise HTTPException(409, "Evaluation is already running")
    run.status, run.error, run.completed_at = RunStatus.queued, None, None
    db.execute(RecommendationRow.__table__.delete().where(RecommendationRow.evaluation_run_id == run.id))
    audit_service.record(db, actor_id=user.id, action="evaluation.resume", entity_type="evaluation_run", entity_id=run.id, ip=client_ip(request))
    db.commit()
    runner.start_background(str(run.id), resume=True)
    return evaluation_service.run_out(db, run)


@router.delete("/{run_id}", status_code=204)
def delete_evaluation(run_id: uuid.UUID, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)) -> None:
    run = get_run_for_user(db, run_id, user)
    if runner.is_active(str(run.id)):
        raise HTTPException(409, "Cannot delete a running evaluation")
    audit_service.record(db, actor_id=user.id, action="evaluation.delete", entity_type="evaluation_run", entity_id=run.id,
                         before={"name": run.name, "outcome": run.outcome}, ip=client_ip(request))
    db.delete(run)
    db.commit()
