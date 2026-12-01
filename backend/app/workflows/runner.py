"""Background execution of evaluation runs (in-process thread; state persisted for resume)."""

from __future__ import annotations

import threading
import traceback
import uuid
from datetime import datetime, timezone

from sqlalchemy import select

from app.agents.schemas.preferences import EvaluationPreferences
from app.core.logging import get_logger, run_id_var
from app.database.models import EvaluationRun, EvaluationRunPlan, RunStatus
from app.database.session import session_scope
from app.workflows import recorder
from app.workflows.mining_evaluation import get_graph
from app.workflows.state import EvaluationState

log = get_logger(__name__)
_active: dict[str, threading.Thread] = {}
_lock = threading.Lock()


def initial_state(run_id: str, resume: bool = False) -> EvaluationState:
    with session_scope() as db:
        run = db.get(EvaluationRun, uuid.UUID(run_id))
        if run is None:
            raise ValueError(f"Run {run_id} not found")
        plan_ids = db.execute(select(EvaluationRunPlan.plan_id).where(EvaluationRunPlan.evaluation_run_id == run.id)).scalars().all()
        return EvaluationState(
            run_id=run_id,
            project_id=str(run.project_id),
            knowledge_base_id=str(run.knowledge_base_id),
            plan_ids=sorted(str(p) for p in plan_ids),
            preferences=EvaluationPreferences.model_validate(run.preferences or {}),
            resume=resume,
            warnings=[],
        )


def execute(run_id: str, resume: bool = False) -> EvaluationState:
    """Run the graph synchronously. Used by the background thread and by tests."""
    token = run_id_var.set(run_id)
    try:
        state = initial_state(run_id, resume)
        recorder.emit(run_id, "run_started", "Evaluation resumed" if resume else "Evaluation started", agent="orchestrator")
        return get_graph().invoke(state)
    except Exception as exc:  # noqa: BLE001 — never leave a run hanging in 'running'
        log.error("Run %s crashed: %s\n%s", run_id, exc, traceback.format_exc())
        with session_scope() as db:
            run = db.get(EvaluationRun, uuid.UUID(run_id))
            if run:
                run.status = RunStatus.failed
                run.error = f"Workflow crashed: {exc}"
                run.completed_at = datetime.now(timezone.utc)
        recorder.emit(run_id, "run_failed", f"Workflow crashed: {exc}", agent="orchestrator")
        raise
    finally:
        run_id_var.reset(token)


def start_background(run_id: str, resume: bool = False) -> bool:
    with _lock:
        t = _active.get(run_id)
        if t and t.is_alive():
            return False

        def target():
            try:
                execute(run_id, resume)
            except Exception:  # noqa: BLE001 — already recorded
                pass
            finally:
                with _lock:
                    _active.pop(run_id, None)

        thread = threading.Thread(target=target, name=f"run-{run_id[:8]}", daemon=True)
        _active[run_id] = thread
        thread.start()
        return True


def is_active(run_id: str) -> bool:
    t = _active.get(run_id)
    return bool(t and t.is_alive())


def mark_orphaned_runs_failed() -> int:
    """On startup, runs left 'running' by a previous process are marked failed (they can be resumed)."""
    with session_scope() as db:
        runs = db.execute(select(EvaluationRun).where(EvaluationRun.status.in_([RunStatus.running, RunStatus.queued]))).scalars().all()
        for r in runs:
            r.status = RunStatus.failed
            r.error = "Interrupted by a server restart. Use 'Resume' to continue from the last completed stage."
        return len(runs)
