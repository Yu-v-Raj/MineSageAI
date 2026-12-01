"""End-to-end tests through the REST API against PostgreSQL, with the labelled fixture LLM.

Scenario from the user-supplied "MineSage AI — Synthetic Test Criteria" sheet (tests/fixtures/data):
  Plan A — 80 kL/day, ₹12 crore  -> eligible
  Plan B — 95 kL/day, ₹9 crore   -> fails TEST-R03 (90 kL/day limit) -> excluded before cost ranking
  Plan C — 75 kL/day, ₹10 crore  -> eligible, RECOMMENDED
"""

from __future__ import annotations

import pytest

from app.llm.base import LLMError
from app.llm.provider import UnconfiguredProvider, set_llm_provider
from tests.fixtures.documents import PLAN_SPECS, criteria_pdf, make_pdf, plan_pages, regulation_pdf

pytestmark = pytest.mark.integration

RULES = ["TEST-R01", "TEST-R02", "TEST-R03", "TEST-R04", "TEST-R05"]
AGENTS = {"orchestrator", "regulatory_research", "document_analysis", "compliance_scrutiny", "technical_cost_evaluation", "decision_recommendation"}


# ---------------------------------------------------------------- helpers
def register(client, email="admin@example.com"):
    r = client.post("/api/auth/register", json={"email": email, "password": "correct-horse-battery", "full_name": "T"})
    assert r.status_code == 201, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}, r.json()["user"]


def setup_kb(client, h, pdf=None, approve=True, is_test=True):
    kb = client.post("/api/regulations/knowledge-bases", json={"name": "Synthetic Test Criteria KB", "jurisdiction": "Test",
                                                               "is_test": is_test}, headers=h).json()
    r = client.post(f"/api/regulations/knowledge-bases/{kb['id']}/documents", headers=h,
                    files={"file": ("MineSage_Synthetic_Test_Criteria.pdf", pdf or criteria_pdf(), "application/pdf")},
                    data={"title": "MineSage AI Synthetic Test Criteria", "authority": "MineSage test team", "version_label": "v1",
                          "effective_date": "2025-01-01"})
    assert r.status_code == 201, r.text
    doc = client.get(f"/api/regulations/documents/{r.json()['id']}", headers=h).json()
    assert doc["processing_status"] == "processed" and doc["extraction_status"] == "completed", doc
    provs = client.get(f"/api/regulations/knowledge-bases/{kb['id']}/provisions", headers=h).json()
    if approve:
        for p in provs:
            assert client.post(f"/api/regulations/provisions/{p['id']}/approve", json={"notes": "ok"}, headers=h).status_code == 200
    return kb, doc, provs


def setup_project(client, h, specs=PLAN_SPECS):
    project = client.post("/api/projects", json={"name": "Synthetic project", "description": "test"}, headers=h).json()
    plans = {}
    for name, spec in specs.items():
        r = client.post(f"/api/projects/{project['id']}/plans", headers=h, data={"name": name},
                        files={"file": (f"{name}.pdf", make_pdf(plan_pages(name, **spec)), "application/pdf")})
        assert r.status_code == 201, r.text
        plans[name] = client.get(f"/api/plans/{r.json()['id']}", headers=h).json()
        assert plans[name]["processing_status"] == "processed"
    return project, plans


def evaluate(client, h, project, kb, plans, **prefs):
    r = client.post("/api/evaluations", headers=h, json={
        "project_id": project["id"], "knowledge_base_id": kb["id"], "plan_ids": [p["id"] for p in plans.values()],
        "preferences": {"horizon_years": 10, **prefs}})
    assert r.status_code == 201, r.text
    return client.get(f"/api/evaluations/{r.json()['id']}/results", headers=h).json()


def plan_by_name(results, name):
    return next(p for p in results["run"]["plans"] if p["name"] == name)


# ---------------------------------------------------------------- the reference scenario
def test_criteria_sheet_scenario_recommends_plan_c(client):
    h, _ = register(client)
    kb, doc, provs = setup_kb(client, h)
    assert sorted(p["requirement_code"] for p in provs) == RULES
    assert all(p["review_status"] == "pending" and p["mandatory"] for p in provs)
    project, plans = setup_project(client, h)
    res = evaluate(client, h, project, kb, plans)

    assert res["run"]["status"] == "completed", res["run"]["error"]
    assert res["run"]["knowledge_base_is_test"] and res["disclaimer"].startswith("SYNTHETIC TEST")
    assert [plan_by_name(res, n)["eligible"] for n in ("Plan A", "Plan B", "Plan C")] == [True, False, True]

    # Per-rule statuses match the sheet's "Expected test outcomes" table.
    for name in ("Plan A", "Plan C"):
        statuses = {r["requirement_code"]: r["status"] for r in res["compliance"][plan_by_name(res, name)["id"]]["results"]}
        assert statuses == {code: "PASS" for code in RULES}, name
    b = {r["requirement_code"]: r for r in res["compliance"][plan_by_name(res, "Plan B")["id"]]["results"]}
    assert b["TEST-R03"]["status"] == "FAIL" and b["TEST-R03"]["method"] == "deterministic"
    assert b["TEST-R03"]["extracted_value"]["normalized_value"] == 95 and b["TEST-R03"]["threshold"]["value"] == 90
    assert b["TEST-R03"]["evidence"][0]["verified"] and b["TEST-R03"]["evidence"][0]["page"] == 2
    assert b["TEST-R05"]["status"] == "PASS"

    rec = res["recommendation"]
    assert rec["outcome"] == "RECOMMENDED" and rec["recommended_plan_name"] == "Plan C"
    assert rec["savings"][0]["vs_plan_name"] == "Plan A" and rec["savings"][0]["amount"] == pytest.approx(2e7)
    rejected = {r["plan_name"]: r for r in rec["rejected"]}
    assert rejected["Plan B"]["stage"] == "compliance" and "TEST-R03" in rejected["Plan B"]["reasons"][0]

    # Plan B is the cheapest overall but never reaches cost ranking.
    totals = {p["plan_name"]: p["total_cost"] for p in res["cost"]["plans"]}
    assert totals == {"Plan A": pytest.approx(12e7), "Plan C": pytest.approx(10e7)}
    assert res["provisions"][b["TEST-R03"]["provision_id"]]["page_number"] == 1

    agents = client.get(f"/api/evaluations/{res['run']['id']}/agents", headers=h).json()
    assert AGENTS <= {a["agent_name"] for a in agents} and all(a["status"] != "failed" for a in agents)
    events = client.get(f"/api/evaluations/{res['run']['id']}/events/history", headers=h).json()
    assert events[0]["event_type"] == "run_started" and events[-1]["event_type"] == "run_completed"
    with client.stream("GET", f"/api/evaluations/{res['run']['id']}/events", headers=h) as s:
        body = "".join(s.iter_text())
    assert "event: run_completed" in body and "event: end" in body

    rep = client.post(f"/api/evaluations/{res['run']['id']}/report", headers=h)
    assert rep.status_code == 200
    pdf = client.get(f"/api/evaluations/{res['run']['id']}/reports/{rep.json()['id']}/download", headers=h)
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")

    dash = client.get("/api/dashboard/summary", headers=h).json()
    assert dash["completed_evaluations"] == 1 and dash["mining_plans"] == 3


def test_stated_total_cost_only_still_ranks(client):
    h, _ = register(client)
    kb, *_ = setup_kb(client, h)
    specs = {n: {**s, "capex_cr": None, "opex_cr": None} for n, s in PLAN_SPECS.items()}
    project, plans = setup_project(client, h, specs)
    res = evaluate(client, h, project, kb, plans)
    assert res["recommendation"]["recommended_plan_name"] == "Plan C"
    assert {p["cost_basis"] for p in res["cost"]["plans"]} == {"stated_total"}


# ---------------------------------------------------------------- failure-mode scenarios
def test_all_plans_fail_gives_no_eligible_plan(client):
    h, _ = register(client)
    kb, *_ = setup_kb(client, h)
    project, plans = setup_project(client, h, {
        "Plan X": {**PLAN_SPECS["Plan A"], "water": 120},
        "Plan Y": {**PLAN_SPECS["Plan C"], "water": 100},
    })
    res = evaluate(client, h, project, kb, plans)
    assert res["recommendation"]["outcome"] == "NO_ELIGIBLE_PLAN"
    assert res["recommendation"]["recommended_plan_id"] is None
    assert res["cost"] is None
    agents = client.get(f"/api/evaluations/{res['run']['id']}/agents", headers=h).json()
    assert any(a["agent_name"] == "technical_cost_evaluation" and a["status"] == "skipped" for a in agents)


def test_missing_evidence_is_not_a_violation_but_blocks(client):
    h, _ = register(client)
    kb, *_ = setup_kb(client, h)
    project, plans = setup_project(client, h, {"Plan Q": {**PLAN_SPECS["Plan C"], "closure": False}})
    res = evaluate(client, h, project, kb, plans)
    comp = res["compliance"][plan_by_name(res, "Plan Q")["id"]]
    assert comp["overall_status"] == "INCOMPLETE"
    assert comp["mandatory_counts"]["FAIL"] == 0 and comp["mandatory_counts"]["INSUFFICIENT_INFORMATION"] == 1
    assert res["recommendation"]["outcome"] == "NO_ELIGIBLE_PLAN"


def test_missing_cost_data_reported_not_assumed_zero(client):
    h, _ = register(client)
    kb, *_ = setup_kb(client, h)
    specs = dict(PLAN_SPECS)
    specs["Plan C"] = {**PLAN_SPECS["Plan C"], "opex_cr": None, "total_cr": None}  # capex alone: TEST-R05 still met
    project, plans = setup_project(client, h, specs)
    res = evaluate(client, h, project, kb, plans)
    rec = res["recommendation"]
    assert plan_by_name(res, "Plan C")["eligible"] is True
    assert rec["recommended_plan_name"] == "Plan A"
    assert any("Plan C" in u and "could be cheaper" in u for u in rec["uncertainties"])
    c = next(p for p in res["cost"]["plans"] if p["plan_name"] == "Plan C")
    assert c["complete"] is False and c["total_cost"] is None and c["rank"] is None


def test_llm_failure_for_one_plan_fails_safely(client, fixture_llm):
    h, _ = register(client)
    kb, *_ = setup_kb(client, h)
    project, plans = setup_project(client, h)
    fixture_llm.fail_on = lambda schema, prompt: LLMError("simulated outage") if schema == "PlanExtraction" and "Plan C" in prompt else None
    res = evaluate(client, h, project, kb, plans)
    assert res["run"]["status"] == "completed"
    c = plan_by_name(res, "Plan C")
    assert c["extraction_failed"] is True and c["eligible"] is False
    assert res["recommendation"]["recommended_plan_name"] == "Plan A"  # C could not be verified, B fails


def test_no_llm_configured_fails_run_with_message(client):
    h, _ = register(client)
    kb, *_ = setup_kb(client, h)
    project, plans = setup_project(client, h, {"Plan A": PLAN_SPECS["Plan A"]})
    set_llm_provider(UnconfiguredProvider("No LLM provider configured."))
    res = evaluate(client, h, project, kb, plans)
    assert res["run"]["status"] == "failed" and "No LLM provider configured" in res["run"]["error"]
    assert res["recommendation"] is None


def test_conflicting_provisions_apply_stricter_and_flag(client):
    h, _ = register(client)
    stricter = ("TEST-R06", "Daily water requirement must not exceed 70 kL/day for this test scenario.", "Mandatory; numeric threshold")
    kb, *_ = setup_kb(client, h, pdf=regulation_pdf(extra_rules=[stricter]))
    project, plans = setup_project(client, h, {"Plan C": PLAN_SPECS["Plan C"]})
    res = evaluate(client, h, project, kb, plans)
    assert len(res["regulatory_context"]["conflicts"]) == 1
    assert plan_by_name(res, "Plan C")["eligible"] is False  # 75 kL/day violates the stricter 70 kL/day rule
    assert any("conflict" in u.lower() for u in res["recommendation"]["uncertainties"])


def test_unapproved_knowledge_base_cannot_be_used(client):
    h, _ = register(client)
    kb, *_ = setup_kb(client, h, approve=False)
    project, plans = setup_project(client, h, {"Plan A": PLAN_SPECS["Plan A"]})
    r = client.post("/api/evaluations", headers=h, json={"project_id": project["id"], "knowledge_base_id": kb["id"],
                                                          "plan_ids": [plans["Plan A"]["id"]]})
    assert r.status_code == 422 and "approved" in r.json()["detail"]


# ---------------------------------------------------------------- integration: KB, uploads, security
def test_hallucinated_regulation_is_rejected_at_ingestion(client):
    h, _ = register(client)
    _, doc, provs = setup_kb(client, h, pdf=regulation_pdf(extra_lines=["HALLUCINATE"]), approve=False)
    assert all("blue" not in p["exact_text"] for p in provs)
    assert "rejected during verification" in (doc["extraction_error"] or "")


def test_duplicate_and_invalid_uploads(client):
    h, _ = register(client)
    project = client.post("/api/projects", json={"name": "P"}, headers=h).json()
    pdf = make_pdf(plan_pages("A", **PLAN_SPECS["Plan A"]))
    url = f"/api/projects/{project['id']}/plans"
    assert client.post(url, headers=h, files={"file": ("a.pdf", pdf, "application/pdf")}).status_code == 201
    assert client.post(url, headers=h, files={"file": ("copy.pdf", pdf, "application/pdf")}).status_code == 409
    assert client.post(url, headers=h, files={"file": ("x.exe", b"MZ", "application/octet-stream")}).status_code == 422
    broken = client.post(url, headers=h, files={"file": ("broken.pdf", b"%PDF-1.4 garbage", "application/pdf")})
    assert broken.status_code == 201
    assert client.get(f"/api/plans/{broken.json()['id']}", headers=h).json()["processing_status"] == "failed"


def test_project_isolation_and_roles(client):
    h_admin, _ = register(client, "admin@example.com")
    h_user, user = register(client, "analyst@example.com")
    assert user["role"] == "analyst"
    kb, _, provs = setup_kb(client, h_admin, approve=False)
    # analysts cannot publish regulatory truth
    assert client.post(f"/api/regulations/provisions/{provs[0]['id']}/approve", json={}, headers=h_user).status_code == 403
    assert client.post("/api/regulations/knowledge-bases", json={"name": "x"}, headers=h_user).status_code == 403
    # projects are private
    p = client.post("/api/projects", json={"name": "Admin project"}, headers=h_admin).json()
    assert client.get(f"/api/projects/{p['id']}", headers=h_user).status_code == 404
    assert client.get("/api/projects", headers=h_user).json() == []
    assert client.get("/api/projects").status_code == 401


def test_editing_approved_provision_requires_reapproval_and_is_audited(client):
    h, _ = register(client)
    kb, _, provs = setup_kb(client, h)
    water = next(p for p in provs if p["requirement_code"] == "TEST-R03")
    body = {k: water[k] for k in ("title", "exact_text", "category", "mandatory", "requirement_type", "parameter_key", "comparator",
                                  "threshold_value", "unit", "section_ref", "page_number")}
    body["threshold_value"] = 85
    r = client.put(f"/api/regulations/provisions/{water['id']}", json=body, headers=h)
    assert r.status_code == 200 and r.json()["review_status"] == "pending" and r.json()["version"] == 2
    body["unit"] = "parsecs"
    assert client.put(f"/api/regulations/provisions/{water['id']}", json=body, headers=h).status_code == 422
    r05 = next(p for p in provs if p["requirement_code"] == "TEST-R05")
    assert r05["required_parameters"][0] == ["annual_production_capacity"]
