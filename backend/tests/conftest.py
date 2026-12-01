from __future__ import annotations

import os
import tempfile

# Configure the environment BEFORE importing the app (settings are cached).
_tmp = tempfile.mkdtemp(prefix="minesage-test-")
os.environ.setdefault("TEST_DATABASE_URL", "postgresql+psycopg://localhost:5432/minesage_ai_test")
os.environ["DATABASE_URL"] = os.environ["TEST_DATABASE_URL"]
os.environ["STORAGE_DIR"] = _tmp
os.environ["ENVIRONMENT"] = "test"
os.environ["GEMINI_API_KEY"] = ""
os.environ["LLM_MAX_ATTEMPTS"] = "2"

import pytest  # noqa: E402
from sqlalchemy import text  # noqa: E402

from app.llm.provider import set_llm_provider  # noqa: E402
from tests.fixtures.fixture_llm import FixtureLLMProvider  # noqa: E402


@pytest.fixture
def fixture_llm():
    provider = FixtureLLMProvider()
    set_llm_provider(provider)
    yield provider
    set_llm_provider(None)


@pytest.fixture(scope="session")
def database():
    from app.database.models import Base
    from app.database.session import configure_engine

    try:
        engine = configure_engine(os.environ["TEST_DATABASE_URL"])
        with engine.begin() as conn:
            conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
    except Exception as exc:  # pragma: no cover
        pytest.skip(f"PostgreSQL test database unavailable: {exc}")
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    yield engine


@pytest.fixture
def db_clean(database):
    from app.database.models import Base

    with database.begin() as conn:
        conn.execute(text("TRUNCATE " + ", ".join(t.name for t in Base.metadata.sorted_tables) + " RESTART IDENTITY CASCADE"))
    yield database


@pytest.fixture
def client(db_clean, fixture_llm, monkeypatch):
    """API client with background work executed synchronously."""
    from fastapi.testclient import TestClient

    from app.main import app
    from app.services import ingestion_service
    from app.workflows import runner

    monkeypatch.setattr(ingestion_service, "run_in_background", lambda fn, *args: fn(*args))
    def run_sync(run_id: str, resume: bool = False) -> bool:
        try:
            runner.execute(run_id, resume)
        except Exception:  # noqa: BLE001 — failure is recorded on the run; tests assert on it
            pass
        return True

    monkeypatch.setattr(runner, "start_background", run_sync)
    with TestClient(app) as c:
        yield c
