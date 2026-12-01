"""TEST-ONLY seeding of the fixture server (tests/fixtures/fixture_server.py) through the public REST API.

Loads the "MineSage AI — Synthetic Test Criteria" sheet (tests/fixtures/data) into a knowledge base flagged as a
synthetic test, approves its TEST-R rules, uploads synthetic Plans A/B/C and starts an evaluation.
Expected result (per the criteria sheet): A and C eligible, B fails TEST-R03, Plan C recommended.

    cd backend && .venv/bin/python -m tests.fixtures.seed_demo
"""

from __future__ import annotations

import os
import time

import httpx

from tests.fixtures.documents import CRITERIA_PDF, PLAN_SPECS, criteria_pdf, make_pdf, plan_pages

API = os.environ.get("API_URL", "http://127.0.0.1:8000/api")
# Test-only account for the fixture server's throwaway test database.
TEST_EMAIL = "qa-admin@example.com"
TEST_PASSWORD = "fixture-only-password-123"

def main() -> None:
    c = httpx.Client(base_url=API, timeout=60)
    r = c.post("/auth/register", json={"email": TEST_EMAIL, "password": TEST_PASSWORD, "full_name": "QA Admin"})
    if r.status_code == 409:
        r = c.post("/auth/login", json={"email": TEST_EMAIL, "password": TEST_PASSWORD})
    r.raise_for_status()
    c.headers["Authorization"] = f"Bearer {r.json()['access_token']}"

    kb = c.post("/regulations/knowledge-bases", json={"name": "MineSage Synthetic Test Criteria", "jurisdiction": "Test only",
                                                      "description": "Invented software-test rules (TEST-R01..R05) — not real law",
                                                      "is_test": True}).json()
    doc = c.post(f"/regulations/knowledge-bases/{kb['id']}/documents",
                 files={"file": (CRITERIA_PDF.name, criteria_pdf(), "application/pdf")},
                 data={"title": "MineSage AI Synthetic Test Criteria", "authority": "MineSage test team", "version_label": "v1",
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
    for name, spec in PLAN_SPECS.items():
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
