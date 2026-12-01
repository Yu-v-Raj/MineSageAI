"""Read models for evaluation results (assembled from relational tables + stored agent outputs)."""

from __future__ import annotations

from collections import defaultdict
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.models import (
    AgentExecution,
    AgentStatus,
    ComplianceResultRow,
    CostEvaluationRow,
    EvaluationRun,
    EvaluationRunPlan,
    KnowledgeBase,
    MiningPlan,
    PlanExtractedField,
    Project,
    RecommendationRow,
    RegulatoryDocument,
    RegulatoryProvision,
    WorkflowEvent,
)
from app.engines.parameters import CATALOGUE
from app.schemas.api import EvaluationOut

STATUSES = ["PASS", "FAIL", "INSUFFICIENT_INFORMATION", "NOT_APPLICABLE"]


def run_out(db: Session, run: EvaluationRun) -> EvaluationOut:
    out = EvaluationOut.model_validate(run)
    out.project_name = db.execute(select(Project.name).where(Project.id == run.project_id)).scalar_one_or_none()
    kb = db.get(KnowledgeBase, run.knowledge_base_id)
    out.knowledge_base_name = kb.name if kb else None
    out.knowledge_base_is_test = bool(kb and kb.is_test)
    rows = db.execute(select(EvaluationRunPlan, MiningPlan.name, MiningPlan.file_name)
                      .join(MiningPlan, EvaluationRunPlan.plan_id == MiningPlan.id)
                      .where(EvaluationRunPlan.evaluation_run_id == run.id).order_by(MiningPlan.name)).all()
    out.plans = [{"id": str(rp.plan_id), "name": name, "file_name": fn, "eligible": rp.eligible, "overall_status": rp.overall_status,
                  "extraction_failed": rp.extraction_failed} for rp, name, fn in rows]
    rec = db.execute(select(RecommendationRow).where(RecommendationRow.evaluation_run_id == run.id)).scalar_one_or_none()
    if rec and rec.recommended_plan_id:
        out.recommended_plan_name = next((p["name"] for p in out.plans if p["id"] == str(rec.recommended_plan_id)), None)
    return out


def _latest_output(db: Session, run_id, agent: str, plan_id=None) -> dict | None:
    q = select(AgentExecution.output).where(
        AgentExecution.evaluation_run_id == run_id, AgentExecution.agent_name == agent,
        AgentExecution.status.in_([AgentStatus.completed, AgentStatus.awaiting_review]), AgentExecution.output.is_not(None))
    q = q.where(AgentExecution.plan_id == plan_id) if plan_id else q.where(AgentExecution.plan_id.is_(None))
    return db.execute(q.order_by(AgentExecution.completed_at.desc()).limit(1)).scalar_one_or_none()


def results(db: Session, run: EvaluationRun) -> dict[str, Any]:
    base = run_out(db, run)
    plan_names = {p["id"]: p["name"] for p in base.plans}

    rows = db.execute(select(ComplianceResultRow).where(ComplianceResultRow.evaluation_run_id == run.id)).scalars().all()
    prov_ids = {r.provision_id for r in rows}
    provisions: dict[str, dict] = {}
    if prov_ids:
        for p, doc_title in db.execute(select(RegulatoryProvision, RegulatoryDocument.title)
                                       .join(RegulatoryDocument, RegulatoryProvision.document_id == RegulatoryDocument.id)
                                       .where(RegulatoryProvision.id.in_(prov_ids))).all():
            provisions[str(p.id)] = {
                "id": str(p.id), "requirement_code": p.requirement_code, "title": p.title, "exact_text": p.exact_text,
                "category": p.category, "mandatory": p.mandatory, "requirement_type": p.requirement_type,
                "parameter_key": p.parameter_key, "comparator": p.comparator, "threshold_value": p.threshold_value,
                "threshold_value_max": p.threshold_value_max, "unit": p.unit, "required_parameters": p.required_parameters,
                "document_id": str(p.document_id),
                "document_title": doc_title, "section_ref": p.section_ref, "page_number": p.page_number, "version": p.version,
            }

    by_plan: dict[str, list[ComplianceResultRow]] = defaultdict(list)
    for r in rows:
        by_plan[str(r.plan_id)].append(r)
    compliance = {}
    for pid, rs in by_plan.items():
        counts = {s: 0 for s in STATUSES}
        mand = {s: 0 for s in STATUSES}
        for r in rs:
            counts[r.status] += 1
            if r.mandatory:
                mand[r.status] += 1
        applicable = len(rs) - counts["NOT_APPLICABLE"]
        overall = "NON_COMPLIANT" if mand["FAIL"] else "INCOMPLETE" if mand["INSUFFICIENT_INFORMATION"] else "COMPLIANT"
        rs.sort(key=lambda r: r.requirement_code)
        compliance[pid] = {
            "plan_id": pid, "plan_name": plan_names.get(pid), "overall_status": overall, "counts": counts, "mandatory_counts": mand,
            "compliance_percentage": round(100 * counts["PASS"] / applicable, 1) if applicable else None,
            "needs_review": sum(1 for r in rs if r.needs_review),
            "results": [{
                "id": str(r.id), "provision_id": str(r.provision_id), "requirement_code": r.requirement_code, "status": r.status,
                "method": r.method, "mandatory": r.mandatory, "reasoning": r.reasoning, "extracted_value": r.extracted_value,
                "threshold": r.threshold, "evidence": r.evidence, "needs_review": r.needs_review, "confidence": r.confidence,
            } for r in rs],
        }

    fields = db.execute(select(PlanExtractedField).where(PlanExtractedField.evaluation_run_id == run.id)).scalars().all()
    profiles: dict[str, list[dict]] = defaultdict(list)
    for f in fields:
        profiles[str(f.plan_id)].append({
            "parameter_key": f.parameter_key, "label": CATALOGUE[f.parameter_key].label if f.parameter_key in CATALOGUE else f.parameter_key,
            "category": CATALOGUE[f.parameter_key].category if f.parameter_key in CATALOGUE else None,
            "value_number": f.value_number, "value_text": f.value_text, "value_bool": f.value_bool, "unit": f.unit,
            "normalized_value": f.normalized_value, "normalized_unit": f.normalized_unit, "page": f.page_number,
            "supporting_text": f.supporting_text, "confidence": f.confidence, "status": f.status,
        })

    cost_rows = db.execute(select(CostEvaluationRow).where(CostEvaluationRow.evaluation_run_id == run.id)).scalars().all()
    cost_meta = _latest_output(db, run.id, "technical_cost_evaluation") or {}
    cost = None
    if cost_rows:
        ordered = sorted(cost_rows, key=lambda c: (c.rank is None, c.rank or 0))
        meta_by_plan = {p["plan_id"]: p for p in cost_meta.get("plans", [])}
        cost = {
            "currency": cost_meta.get("currency", ordered[0].currency), "horizon_years": ordered[0].horizon_years,
            "discount_rate_pct": cost_meta.get("discount_rate_pct"), "ranking_basis": cost_meta.get("ranking_basis"),
            "tied_plan_ids": cost_meta.get("tied_plan_ids", []), "tie_break_explanation": cost_meta.get("tie_break_explanation"),
            "commentary": cost_meta.get("commentary"),
            "plans": [{
                "plan_id": str(c.plan_id), "plan_name": plan_names.get(str(c.plan_id)), "capex": c.capex, "opex_annual": c.opex_annual,
                "total_cost": c.total_cost, "cost_basis": meta_by_plan.get(str(c.plan_id), {}).get("cost_basis"),
                "stated_total_cost": meta_by_plan.get(str(c.plan_id), {}).get("stated_total_cost"),
                "computed_total_cost": meta_by_plan.get(str(c.plan_id), {}).get("computed_total_cost"), "cost_per_tonne": c.cost_per_tonne, "breakdown": c.breakdown,
                "technical_metrics": c.technical_metrics, "complete": c.complete, "missing_items": c.missing_items, "rank": c.rank,
                "notes": meta_by_plan.get(str(c.plan_id), {}).get("notes", []),
                "opex_derived_from_components": meta_by_plan.get(str(c.plan_id), {}).get("opex_derived_from_components", False),
            } for c in ordered],
        }

    rec = db.execute(select(RecommendationRow).where(RecommendationRow.evaluation_run_id == run.id)).scalar_one_or_none()
    recommendation = None
    if rec:
        recommendation = {
            "outcome": rec.outcome, "recommended_plan_id": str(rec.recommended_plan_id) if rec.recommended_plan_id else None,
            "recommended_plan_name": plan_names.get(str(rec.recommended_plan_id)) if rec.recommended_plan_id else None,
            "rationale": rec.rationale, "rejected": rec.rejected, "savings": rec.savings, "strengths": rec.strengths,
            "uncertainties": rec.uncertainties, "narrative": rec.narrative, "narrative_source": rec.narrative_source,
        }

    reg = _latest_output(db, run.id, "regulatory_research") or {}
    final = db.execute(select(WorkflowEvent.payload).where(WorkflowEvent.evaluation_run_id == run.id, WorkflowEvent.event_type == "run_completed")
                       .order_by(WorkflowEvent.seq.desc()).limit(1)).scalar_one_or_none() or {}
    return {
        "run": base.model_dump(mode="json"),
        "provisions": provisions,
        "compliance": compliance,
        "profiles": profiles,
        "cost": cost,
        "recommendation": recommendation,
        "regulatory_context": {"conflicts": reg.get("conflicts", []), "excluded": reg.get("excluded", []),
                               "provision_count": len(reg.get("provisions", []))},
        "warnings": final.get("warnings", []),
        "disclaimer": ("SYNTHETIC TEST: evaluated against a test knowledge base of invented rules — not a real regulatory "
                       "determination. " if base.knowledge_base_is_test else "")
                      + "Preliminary, evidence-based assessment. Not regulatory approval. Requires review by qualified professionals.",
    }
