"""TEST-ONLY server: runs the real API with the rule-based FixtureLLMProvider against the TEST database.

Purpose: manual/UI QA of the full workflow without a Gemini key. Every agent, the workflow, persistence and
the UI run for real; only the LLM is replaced by the labelled fixture. The UI shows a "fixture LLM" banner.
Refuses to start unless the database name ends with `_test`.

    cd backend && .venv/bin/python -m tests.fixtures.fixture_server
"""

from __future__ import annotations

import os
import sys

os.environ["DATABASE_URL"] = os.environ.get("TEST_DATABASE_URL", "postgresql+psycopg://localhost:5432/minesage_ai_test")
os.environ["ENVIRONMENT"] = "test"
os.environ.setdefault("STORAGE_DIR", os.path.join(os.path.dirname(__file__), "..", "..", "storage-test"))

if not os.environ["DATABASE_URL"].rsplit("/", 1)[-1].endswith("_test"):
    sys.exit("Refusing to run the fixture server against a non-test database.")

import uvicorn  # noqa: E402

from app.database.models import Base  # noqa: E402
from app.database.session import configure_engine  # noqa: E402
from app.llm.provider import set_llm_provider  # noqa: E402
from tests.fixtures.fixture_llm import FixtureLLMProvider  # noqa: E402

if __name__ == "__main__":
    engine = configure_engine(os.environ["DATABASE_URL"])
    if "--reset" in sys.argv:
        Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    set_llm_provider(FixtureLLMProvider())
    from app.main import app

    uvicorn.run(app, host="127.0.0.1", port=int(os.environ.get("PORT", "8000")))
