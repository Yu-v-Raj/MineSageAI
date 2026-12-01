"""FastAPI application factory."""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import func, select

from app.api.routes import auth, dashboard, documents, evaluations, projects, regulations, reports
from app.core.config import get_settings
from app.core.logging import configure_logging, get_logger
from app.core.security import hash_password
from app.database.models import User, UserRole
from app.database.session import session_scope

log = get_logger(__name__)


def _bootstrap_admin() -> None:
    s = get_settings()
    if not (s.bootstrap_admin_email and s.bootstrap_admin_password):
        return
    with session_scope() as db:
        if db.execute(select(func.count()).select_from(User)).scalar_one() == 0:
            db.add(User(email=s.bootstrap_admin_email.lower(), full_name="Administrator",
                        password_hash=hash_password(s.bootstrap_admin_password), role=UserRole.admin))
            log.info("Bootstrap admin created: %s", s.bootstrap_admin_email)


@asynccontextmanager
async def lifespan(app: FastAPI):
    from app.workflows.runner import mark_orphaned_runs_failed

    s = get_settings()
    s.storage_dir.mkdir(parents=True, exist_ok=True)
    try:
        _bootstrap_admin()
        n = mark_orphaned_runs_failed()
        if n:
            log.warning("Marked %s interrupted run(s) as failed (resumable)", n)
    except Exception as exc:  # noqa: BLE001 — keep the API up so /health can report the problem
        log.error("Startup database tasks failed: %s", exc)
    yield


def create_app() -> FastAPI:
    s = get_settings()
    configure_logging(s.debug)
    app = FastAPI(title="MineSage AI API", version="0.1.0", lifespan=lifespan,
                  description="Multi-agent mining plan evaluation. Outputs are preliminary assessments requiring qualified human review.")
    app.add_middleware(CORSMiddleware, allow_origins=s.cors_origins, allow_credentials=True, allow_methods=["*"], allow_headers=["*"])
    for r in (auth.router, projects.router, documents.router, regulations.router, evaluations.router, reports.router, dashboard.router):
        app.include_router(r, prefix="/api")

    @app.get("/api/health", tags=["system"])
    def health() -> dict:
        from sqlalchemy import text

        try:
            with session_scope() as db:
                db.execute(text("select 1"))
            db_ok = True
        except Exception:  # noqa: BLE001
            db_ok = False
        return {"status": "ok" if db_ok else "degraded", "database": db_ok}

    return app


app = create_app()
