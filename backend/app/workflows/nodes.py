"""LangGraph node functions. Each node = one agent step, persisted and streamed via `recorder`."""

from __future__ import annotations

import traceback
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timezone

from sqlalchemy import func, select

from app.agents.compliance_scrutiny import ComplianceScrutinyAgent
from app.agents.decision_recommendation import DecisionRecommendationAgent
from app.agents.document_analysis import DocumentAnalysisAgent, PlanDocumentContext
from app.agents.orchestrator import Orchestrator
from app.agents.regulatory_research import RegulatoryResearchAgent
from app.agents.schemas.compliance import GateResult, PlanComplianceReport
from app.agents.schemas.decision import Recommendation
from app.agents.schemas.plan import PlanProfile
from app.agents.schemas.regulatory import RegulatoryContext
from app.agents.technical_cost_evaluation import TechnicalCostEvaluationAgent
from app.agents.tools.plan_tools import load_plan_pages, make_plan_retriever
from app.agents.tools.regulatory_tools import load_provision_candidates
from app.core.logging import agent_var, get_logger
from app.database.models import AgentStatus, EvaluationRun, MiningPlan, ProcessingStatus, RegulatoryProvision, ReviewStatus, RunStatus
from app.database.session import session_scope
from app.llm.provider import get_llm_provider
from app.llm.retry import call_with_retry
from app.workflows import persistence, recorder
from app.workflows.state import EvaluationState

log = get_logger(__name__)
MAX_PLAN_WORKERS = 4


def _fatal(state: EvaluationState, agent: str, ex_id: str | None, exc: BaseException) -> dict:
    msg = f"{agent} failed: {exc}"
    log.error("%s\n%s", msg, traceback.format_exc())
    if ex_id:
        recorder.fail(state["run_id"], ex_id, msg)
    return {"fatal_error": msg}


# ---------------------------------------------------------------------------- orchestrator: initialize
def initialize(state: EvaluationState) -> dict:
    run_id = state["run_id"]
    agent_var.set("orchestrator")
    recorder.set_stage(run_id, "initialize")
    ex_id = recorder.start(run_id, "orchestrator", "Validate inputs and initialise the evaluation workflow",
                           input_digest={"plans": len(state["plan_ids"]), "knowledge_base_id": state["knowledge_base_id"]})
    try:
        with session_scope() as db:
            run = db.get(EvaluationRun, uuid.UUID(run_id))
            assert run is not None
            run.status = RunStatus.running
            run.started_at = run.started_at or datetime.now(timezone.utc)
            run.error = None
            plans = db.execute(select(MiningPlan).where(MiningPlan.id.in_([uuid.UUID(p) for p in state["plan_ids"]]))).scalars().all()
            problems = []
            if len(plans) != len(state["plan_ids"]):
                problems.append("One or more selected mining plans no longer exist.")
            for p in plans:
                if str(p.project_id) != state["project_id"]:
                    problems.append(f"Plan {p.name} does not belong to this project.")
                if p.processing_status != ProcessingStatus.processed:
                    problems.append(f"Plan {p.name} is not processed (status: {p.processing_status.value}).")
            approved = db.execute(select(func.count()).select_from(RegulatoryProvision).where(
                RegulatoryProvision.knowledge_base_id == uuid.UUID(state["knowledge_base_id"]),
                RegulatoryProvision.review_status == ReviewStatus.approved)).scalar_one()
            if approved == 0:
                problems.append("The selected knowledge base has no approved regulatory provisions.")
            llm = get_llm_provider()
            if not llm.is_configured():
                problems.append(getattr(llm, "reason", "LLM provider is not configured."))
            plan_names = {str(p.id): p.name for p in plans}
            plan_docs = {str(p.id): p.file_name for p in plans}
        if problems:
            recorder.fail(run_id, ex_id, " ".join(problems))
            return {"fatal_error": " ".join(problems), "plan_names": plan_names, "plan_documents": plan_docs}
        recorder.complete(run_id, ex_id, f"Workflow initialised: {len(plans)} plan(s), {approved} approved provision(s) available.",
                          output={"plan_names": plan_names, "approved_provisions": approved})
        return {"plan_names": plan_names, "plan_documents": plan_docs, "fatal_error": None, "warnings": []}
    except Exception as exc:  # noqa: BLE001
        return _fatal(state, "orchestrator", ex_id, exc)


# ---------------------------------------------------------------------------- agent 2
def regulatory_research(state: EvaluationState) -> dict:
    run_id = state["run_id"]
    agent_var.set("regulatory_research")
    if state.get("resume") and (cached := recorder.completed_output(run_id, "regulatory_research")):
        return {"regulatory_context": RegulatoryContext.model_validate(cached)}
    recorder.set_stage(run_id, "regulatory_research")
    ex_id = recorder.start(run_id, "regulatory_research", "Load approved, in-force provisions and detect conflicts")
    try:
        prefs = state["preferences"]
        with session_scope() as db:
            candidates = load_provision_candidates(db, uuid.UUID(state["knowledge_base_id"]))
        agent = RegulatoryResearchAgent(get_llm_provider())
        ctx = agent.build_context(state["knowledge_base_id"], candidates, prefs.evaluation_date or date.today())
        if not ctx.provisions:
            raise ValueError("No approved provisions are in force for the evaluation date.")
        mandatory = sum(1 for p in ctx.provisions if p.mandatory)
        summary = (f"{len(ctx.provisions)} provision(s) in force ({mandatory} mandatory); {len(ctx.excluded)} excluded; "
                   f"{len(ctx.conflicts)} conflict(s) detected.")
        status = AgentStatus.awaiting_review if ctx.conflicts else AgentStatus.completed
        recorder.complete(run_id, ex_id, summary, output=ctx.model_dump(mode="json"), status=status)
        warnings = [f"Regulatory conflict: {c.description}" for c in ctx.conflicts]
        return {"regulatory_context": ctx, "warnings": warnings}
    except Exception as exc:  # noqa: BLE001
        return _fatal(state, "regulatory_research", ex_id, exc)


# ---------------------------------------------------------------------------- agent 3
def document_analysis(state: EvaluationState) -> dict:
    run_id = state["run_id"]
    agent_var.set("document_analysis")
    recorder.set_stage(run_id, "document_analysis")
    umbrella = recorder.start(run_id, "document_analysis", f"Extract structured profiles from {len(state['plan_ids'])} mining plan(s)")
    agent = DocumentAnalysisAgent(get_llm_provider())
    prefs = state["preferences"]
    names, docs = state.get("plan_names", {}), state.get("plan_documents", {})

    def analyse(pid: str) -> tuple[str, PlanProfile | None, str | None, list[str]]:
        if state.get("resume") and (cached := recorder.completed_output(run_id, "document_analysis", pid)):
            return pid, PlanProfile.model_validate(cached), None, []
        ex_id = recorder.start(run_id, "document_analysis", f"Analyse {names.get(pid, pid)}", plan_id=pid)
        try:
            pages = load_plan_pages(uuid.UUID(pid))
            ctx = PlanDocumentContext(plan_id=pid, plan_name=names.get(pid, pid), document_name=docs.get(pid, ""), pages=pages)
            profile = call_with_retry(lambda: agent.analyze(ctx, prefs),
                                      on_retry=lambda n, e: recorder.emit(run_id, "warning", f"Retrying {names.get(pid)}: {e}", "document_analysis"))
            persistence.save_profile(run_id, profile)
            found = sum(1 for f in profile.fields.values() if f.usable)
            status = AgentStatus.awaiting_review if profile.warnings else AgentStatus.completed
            recorder.complete(run_id, ex_id, f"{found}/{len(profile.fields)} parameters extracted with verified evidence; "
                                             f"{len(profile.warnings)} need clarification.",
                              output=profile.model_dump(mode="json"), status=status)
            return pid, profile, None, [f"{profile.plan_name}: {w}" for w in profile.warnings]
        except Exception as exc:  # noqa: BLE001 — one plan's failure must not stop the others
            log.error("Plan %s analysis failed: %s", pid, exc)
            recorder.fail(run_id, ex_id, str(exc))
            persistence.mark_extraction_failed(run_id, pid)
            return pid, None, str(exc), []

    with ThreadPoolExecutor(max_workers=MAX_PLAN_WORKERS) as pool:
        results = list(pool.map(analyse, state["plan_ids"]))
    profiles = {pid: p for pid, p, _, _ in results if p is not None}
    failures = {pid: err for pid, _, err, _ in results if err}
    warnings = [w for *_, ws in results for w in ws]
    summary = f"{len(profiles)} plan(s) profiled, {len(failures)} failed."
    if failures and not profiles:
        recorder.fail(run_id, umbrella, "All plan analyses failed: " + "; ".join(failures.values()))
    else:
        recorder.complete(run_id, umbrella, summary, output={"profiled": list(profiles), "failed": failures},
                          status=AgentStatus.awaiting_review if failures or warnings else AgentStatus.completed)
    return {"plan_profiles": profiles, "extraction_failures": failures,
            "warnings": warnings + [f"{names.get(p, p)}: analysis failed — {e}" for p, e in failures.items()]}


# ---------------------------------------------------------------------------- orchestrator: join
def validate_inputs(state: EvaluationState) -> dict:
    run_id = state["run_id"]
    if state.get("fatal_error"):
        return {}
    ex_id = recorder.start(run_id, "orchestrator", "Validate regulatory context and plan profiles before compliance scrutiny")
    if state.get("regulatory_context") is None:
        recorder.fail(run_id, ex_id, "Regulatory context unavailable")
        return {"fatal_error": "Regulatory context unavailable; compliance cannot be evaluated."}
    profiles = state.get("plan_profiles", {})
    failures = state.get("extraction_failures", {})
    recorder.complete(run_id, ex_id, f"Inputs ready: {len(profiles)} profile(s), {len(failures)} plan(s) without profile "
                                     "(will be recorded as insufficient information).")
    return {}


# ---------------------------------------------------------------------------- agent 4
def compliance_scrutiny(state: EvaluationState) -> dict:
    run_id = state["run_id"]
    agent_var.set("compliance_scrutiny")
    recorder.set_stage(run_id, "compliance_scrutiny")
    ctx: RegulatoryContext = state["regulatory_context"]
    profiles: dict[str, PlanProfile] = state.get("plan_profiles", {})
    failures = state.get("extraction_failures", {})
    prefs = state["preferences"]
    umbrella = recorder.start(run_id, "compliance_scrutiny",
                              f"Evaluate {len(profiles)} plan(s) against {len(ctx.provisions)} provision(s)")
    agent = ComplianceScrutinyAgent(get_llm_provider())

    def scrutinise(pid: str) -> tuple[str, PlanComplianceReport | None, list[str]]:
        profile = profiles[pid]
        ex_id = recorder.start(run_id, "compliance_scrutiny", f"Scrutinise {profile.plan_name}", plan_id=pid)
        warnings: list[str] = []
        try:
            report = agent.evaluate_plan(ctx, profile, load_plan_pages(uuid.UUID(pid)), make_plan_retriever(uuid.UUID(pid)), prefs, warnings)
            m = report.mandatory_counts
            flagged = sum(1 for r in report.results if r.needs_review)
            recorder.complete(run_id, ex_id,
                              f"{report.overall_status}: mandatory PASS {m['PASS']}, FAIL {m['FAIL']}, "
                              f"INSUFFICIENT {m['INSUFFICIENT_INFORMATION']}, N/A {m['NOT_APPLICABLE']}; {flagged} flagged for review.",
                              output=report.model_dump(mode="json"),
                              status=AgentStatus.awaiting_review if flagged else AgentStatus.completed)
            return pid, report, warnings
        except Exception as exc:  # noqa: BLE001
            recorder.fail(run_id, ex_id, str(exc))
            return pid, None, [*warnings, f"{profile.plan_name}: compliance scrutiny failed — {exc}"]

    try:
        with ThreadPoolExecutor(max_workers=MAX_PLAN_WORKERS) as pool:
            out = list(pool.map(scrutinise, list(profiles)))
        reports = {pid: r for pid, r, _ in out if r is not None}
        warnings = [w for *_, ws in out for w in ws]
        # Orchestrator validation: fill gaps, downgrade unevidenced passes.
        reports, issues = Orchestrator.validate_compliance(state["plan_ids"], ctx, reports, failures)
        persistence.save_compliance(run_id, reports)
        recorder.complete(run_id, umbrella, f"Compliance evaluated for {len(reports)} plan(s); {len(issues)} validation correction(s).",
                          output={"validation_issues": issues})
        return {"compliance": reports, "warnings": warnings + issues}
    except Exception as exc:  # noqa: BLE001
        return _fatal(state, "compliance_scrutiny", umbrella, exc)


# ---------------------------------------------------------------------------- orchestrator: gate
def compliance_gate(state: EvaluationState) -> dict:
    run_id = state["run_id"]
    recorder.set_stage(run_id, "compliance_gate")
    ex_id = recorder.start(run_id, "orchestrator", "Apply mandatory compliance gate")
    try:
        gate = Orchestrator.gate(state["plan_ids"], state["compliance"], state.get("extraction_failures", {}))
        persistence.save_gate(run_id, gate, state["compliance"])
        names = state.get("plan_names", {})
        recorder.complete(run_id, ex_id,
                          f"Eligible: {', '.join(names.get(p, p) for p in gate.eligible_plan_ids) or 'none'}. "
                          f"Ineligible: {', '.join(names.get(p, p) for p in gate.ineligible) or 'none'}.",
                          output=gate.model_dump(mode="json"))
        return {"gate": gate}
    except Exception as exc:  # noqa: BLE001
        return _fatal(state, "orchestrator", ex_id, exc)


# ---------------------------------------------------------------------------- agent 5
def technical_cost_evaluation(state: EvaluationState) -> dict:
    run_id = state["run_id"]
    agent_var.set("technical_cost_evaluation")
    recorder.set_stage(run_id, "technical_cost_evaluation")
    gate: GateResult = state["gate"]
    ex_id = recorder.start(run_id, "technical_cost_evaluation", f"Compare cost and technical metrics of {len(gate.eligible_plan_ids)} eligible plan(s)")
    try:
        warnings: list[str] = []
        agent = TechnicalCostEvaluationAgent(get_llm_provider())
        profiles = [state["plan_profiles"][pid] for pid in gate.eligible_plan_ids]
        cost = agent.evaluate(profiles, state["preferences"], warnings)
        persistence.save_cost(run_id, cost)
        complete = sum(1 for p in cost.plans if p.complete)
        recorder.complete(run_id, ex_id, f"{complete}/{len(cost.plans)} eligible plan(s) have complete cost data. {cost.ranking_basis}",
                          output=cost.model_dump(mode="json"),
                          status=AgentStatus.completed if complete == len(cost.plans) else AgentStatus.awaiting_review)
        return {"cost": cost, "warnings": warnings}
    except Exception as exc:  # noqa: BLE001
        return _fatal(state, "technical_cost_evaluation", ex_id, exc)


# ---------------------------------------------------------------------------- agent 6
def decision_recommendation(state: EvaluationState) -> dict:
    run_id = state["run_id"]
    agent_var.set("decision_recommendation")
    recorder.set_stage(run_id, "decision_recommendation")
    if not state["gate"].eligible_plan_ids:
        recorder.skip(run_id, "technical_cost_evaluation", "Skipped: no plan passed the mandatory compliance gate.")
    ex_id = recorder.start(run_id, "decision_recommendation", "Prepare explainable recommendation")
    try:
        warnings: list[str] = []
        agent = DecisionRecommendationAgent(get_llm_provider())
        rec = agent.decide(state.get("plan_names", {}), state["gate"], state["compliance"], state.get("cost"),
                           state["regulatory_context"], warnings)
        persistence.save_recommendation(run_id, rec)
        label = rec.recommended_plan_name if rec.outcome == "RECOMMENDED" else rec.outcome.replace("_", " ")
        recorder.complete(run_id, ex_id, f"Outcome: {label} (narrative: {rec.narrative_source}).", output=rec.model_dump(mode="json"),
                          status=AgentStatus.awaiting_review if rec.uncertainties else AgentStatus.completed)
        return {"recommendation": rec, "warnings": warnings}
    except Exception as exc:  # noqa: BLE001
        return _fatal(state, "decision_recommendation", ex_id, exc)


# ---------------------------------------------------------------------------- orchestrator: finalize
def finalize(state: EvaluationState) -> dict:
    run_id = state["run_id"]
    recorder.set_stage(run_id, "finalize")
    fatal = state.get("fatal_error")
    rec: Recommendation | None = state.get("recommendation")
    with session_scope() as db:
        run = db.get(EvaluationRun, uuid.UUID(run_id))
        assert run is not None
        run.completed_at = datetime.now(timezone.utc)
        if fatal:
            run.status, run.error = RunStatus.failed, fatal
        else:
            run.status, run.outcome = RunStatus.completed, rec.outcome if rec else None
    if fatal:
        recorder.emit(run_id, "run_failed", fatal, agent="orchestrator")
    else:
        recorder.emit(run_id, "run_completed", f"Evaluation completed: {rec.outcome if rec else 'no outcome'}", agent="orchestrator",
                      payload={"warnings": state.get("warnings", [])[:50]})
    return {}

