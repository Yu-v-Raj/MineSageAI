"""TEST-ONLY seeding of the fixture server (tests/fixtures/fixture_server.py) through the public REST API.

Creates a synthetic knowledge base (approved), a project with synthetic Plans A/B/C, and starts an evaluation.
All documents are synthetic test data — not real regulations or mining plans.

    cd backend && .venv/bin/python -m tests.fixtures.seed_demo
"""

from __future__ import annotations

import os
import time

import httpx

from tests.fixtures.documents import make_pdf, plan_pages, regulation_pdf

API = os.environ.get("API_URL", "http://127.0.0.1:8000/api")
# Test-only account for the fixture server's throwaway test database.
TEST_EMAIL = "qa-admin@example.com"
TEST_PASSWORD = "fixture-only-password-123"

PLANS = {
    "Plan A": dict(bench=5, water=250, green=10, capex_cr=8, opex_cr=0.4),
    "Plan B": dict(bench=8, water=200, green=8, capex_cr=6, opex_cr=0.3),
    "Plan C": dict(bench=6, water=280, green=7.5, capex_cr=7, opex_cr=0.3),
}


def main() -> None:
    c = httpx.Client(base_url=API, timeout=60)
    r = c.post("/auth/register", json={"email": TEST_EMAIL, "password": TEST_PASSWORD, "full_name": "QA Admin"})
    if r.status_code == 409:
        r = c.post("/auth/login", json={"email": TEST_EMAIL, "password": TEST_PASSWORD})
    r.raise_for_status()
    c.headers["Authorization"] = f"Bearer {r.json()['access_token']}"

    kb = c.post("/regulations/knowledge-bases", json={"name": "Synthetic Test Rules", "jurisdiction": "Test jurisdiction",
                                                      "description": "Synthetic regulations for QA — not real law"}).json()
    doc = c.post(f"/regulations/knowledge-bases/{kb['id']}/documents",
                 files={"file": ("synthetic-rules.pdf", regulation_pdf(), "application/pdf")},
                 data={"title": "Synthetic Mining Rules (TEST)", "authority": "Test Authority", "version_label": "2026 v1",
                       "effective_date": "2025-01-01"}).json()
    for _ in range(60):
        d = c.get(f"/regulations/documents/{doc['id']}").json()
        if d["extraction_status"] in ("completed", "failed", "skipped"):
            break
        time.sleep(0.5)
    provs = c.get(f"/regulations/knowledge-bases/{kb['id']}/provisions").json()
    for p in provs:
        c.post(f"/regulations/provisions/{p['id']}/approve", json={"notes": "QA seed"})

    project = c.post("/projects", json={"name": "Synthetic limestone block (TEST)", "description": "Three synthetic plans for QA"}).json()
    ids = []
    for name, spec in PLANS.items():
        p = c.post(f"/projects/{project['id']}/plans", data={"name": name},
                   files={"file": (f"{name}.pdf", make_pdf(plan_pages(name, **spec)), "application/pdf")}).json()
        ids.append(p["id"])
    for _ in range(60):
        if all(c.get(f"/plans/{i}").json()["processing_status"] == "processed" for i in ids):
            break
        time.sleep(0.5)
    run = c.post("/evaluations", json={"project_id": project["id"], "knowledge_base_id": kb["id"], "plan_ids": ids,
                                       "name": "QA evaluation — Plans A/B/C", "preferences": {"horizon_years": 10}}).json()
    print(f"Seeded: kb={kb['id']} project={project['id']} evaluation={run['id']} provisions={len(provs)}")


if __name__ == "__main__":
    main()
