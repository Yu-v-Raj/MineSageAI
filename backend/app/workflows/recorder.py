"""Persists agent executions and workflow events — the source of truth for live monitoring."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select

from app.database.models import AgentExecution, AgentStatus, EvaluationRun, WorkflowEvent
from app.database.session import session_scope


def _now() -> datetime:
    return datetime.now(timezone.utc)


def emit(run_id: str, event_type: str, message: str, agent: str | None = None, payload: dict[str, Any] | None = None) -> None:
    with session_scope() as db:
        db.add(WorkflowEvent(evaluation_run_id=uuid.UUID(run_id), agent_name=agent, event_type=event_type, message=message, payload=payload))


def set_stage(run_id: str, stage: str) -> None:
    with session_scope() as db:
        run = db.get(EvaluationRun, uuid.UUID(run_id))
        if run:
            run.current_stage = stage
    emit(run_id, "stage_started", f"Stage: {stage.replace('_', ' ')}", agent="orchestrator", payload={"stage": stage})


def start(run_id: str, agent: str, task: str, plan_id: str | None = None, input_digest: dict[str, Any] | None = None) -> str:
    with session_scope() as db:
        ex = AgentExecution(evaluation_run_id=uuid.UUID(run_id), agent_name=agent, task=task, status=AgentStatus.running,
                            plan_id=uuid.UUID(plan_id) if plan_id else None, started_at=_now(), input_digest=input_digest)
        db.add(ex)
        db.flush()
        ex_id = str(ex.id)
    emit(run_id, "agent_started", task, agent=agent, payload={"execution_id": ex_id, "plan_id": plan_id})
    return ex_id


def complete(run_id: str, execution_id: str, summary: str, output: dict[str, Any] | None = None,
             status: AgentStatus = AgentStatus.completed) -> None:
    with session_scope() as db:
        ex = db.get(AgentExecution, uuid.UUID(execution_id))
        assert ex is not None
        ex.status = status
        ex.completed_at = _now()
        ex.duration_ms = int((ex.completed_at - ex.started_at).total_seconds() * 1000) if ex.started_at else None
        ex.summary = summary
        ex.output = output
        agent, plan_id = ex.agent_name, ex.plan_id
    emit(run_id, "agent_completed" if status != AgentStatus.awaiting_review else "agent_awaiting_review", summary, agent=agent,
         payload={"execution_id": execution_id, "plan_id": str(plan_id) if plan_id else None, "status": status.value})


def fail(run_id: str, execution_id: str, error: str) -> None:
    with session_scope() as db:
        ex = db.get(AgentExecution, uuid.UUID(execution_id))
        assert ex is not None
        ex.status = AgentStatus.failed
        ex.completed_at = _now()
        ex.duration_ms = int((ex.completed_at - ex.started_at).total_seconds() * 1000) if ex.started_at else None
        ex.error = error[:4000]
        agent, plan_id = ex.agent_name, ex.plan_id
    emit(run_id, "agent_failed", error[:500], agent=agent, payload={"execution_id": execution_id, "plan_id": str(plan_id) if plan_id else None})


def skip(run_id: str, agent: str, reason: str) -> None:
    with session_scope() as db:
        db.add(AgentExecution(evaluation_run_id=uuid.UUID(run_id), agent_name=agent, task=reason, status=AgentStatus.skipped,
                              started_at=_now(), completed_at=_now(), duration_ms=0, summary=reason))
    emit(run_id, "agent_skipped", reason, agent=agent)


def completed_output(run_id: str, agent: str, plan_id: str | None = None) -> dict[str, Any] | None:
    """Latest successful output for a stage (used to resume interrupted runs)."""
    with session_scope() as db:
        q = select(AgentExecution).where(
            AgentExecution.evaluation_run_id == uuid.UUID(run_id),
            AgentExecution.agent_name == agent,
            AgentExecution.status.in_([AgentStatus.completed, AgentStatus.awaiting_review]),
            AgentExecution.output.is_not(None),
        )
        q = q.where(AgentExecution.plan_id == uuid.UUID(plan_id)) if plan_id else q.where(AgentExecution.plan_id.is_(None))
        ex = db.execute(q.order_by(AgentExecution.completed_at.desc()).limit(1)).scalar_one_or_none()
        return ex.output if ex else None
