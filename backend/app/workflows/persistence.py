"""Idempotent persistence of agent outputs into relational tables (delete-then-insert per run/plan)."""

from __future__ import annotations

import uuid

from sqlalchemy import delete, update

from app.agents.schemas.compliance import GateResult, PlanComplianceReport
from app.agents.schemas.cost import CostComparison
from app.agents.schemas.decision import Recommendation
from app.agents.schemas.plan import PlanProfile
from app.database.models import (
    ComplianceResultRow,
    CostEvaluationRow,
    EvaluationRunPlan,
    PlanExtractedField,
    RecommendationRow,
)
from app.database.session import session_scope


def save_profile(run_id: str, profile: PlanProfile) -> None:
    rid, pid = uuid.UUID(run_id), uuid.UUID(profile.plan_id)
    with session_scope() as db:
        db.execute(delete(PlanExtractedField).where(PlanExtractedField.evaluation_run_id == rid, PlanExtractedField.plan_id == pid))
        for f in profile.fields.values():
            db.add(PlanExtractedField(
                evaluation_run_id=rid, plan_id=pid, parameter_key=f.parameter_key, value_number=f.value_number,
                value_text=f.value_text, value_bool=f.value_bool, unit=f.unit, normalized_value=f.normalized_value,
                normalized_unit=f.normalized_unit, page_number=f.page, supporting_text=f.supporting_text,
                confidence=f.confidence, status=f.status.value,
            ))


def mark_extraction_failed(run_id: str, plan_id: str) -> None:
    with session_scope() as db:
        db.execute(update(EvaluationRunPlan)
                   .where(EvaluationRunPlan.evaluation_run_id == uuid.UUID(run_id), EvaluationRunPlan.plan_id == uuid.UUID(plan_id))
                   .values(extraction_failed=True))


def save_compliance(run_id: str, reports: dict[str, PlanComplianceReport]) -> None:
    rid = uuid.UUID(run_id)
    with session_scope() as db:
        db.execute(delete(ComplianceResultRow).where(ComplianceResultRow.evaluation_run_id == rid))
        for report in reports.values():
            for r in report.results:
                db.add(ComplianceResultRow(
                    evaluation_run_id=rid, plan_id=uuid.UUID(r.plan_id), provision_id=uuid.UUID(r.provision_id),
                    requirement_code=r.requirement_code, status=r.status.value, method=r.method, mandatory=r.mandatory,
                    reasoning=r.reasoning, extracted_value=r.extracted_value, threshold=r.threshold,
                    evidence=[e.model_dump(mode="json") for e in r.evidence], needs_review=r.needs_review, confidence=r.confidence,
                ))


def save_gate(run_id: str, gate: GateResult, reports: dict[str, PlanComplianceReport]) -> None:
    rid = uuid.UUID(run_id)
    with session_scope() as db:
        for pid, report in reports.items():
            db.execute(update(EvaluationRunPlan)
                       .where(EvaluationRunPlan.evaluation_run_id == rid, EvaluationRunPlan.plan_id == uuid.UUID(pid))
                       .values(eligible=pid in gate.eligible_plan_ids, overall_status=report.overall_status))


def save_cost(run_id: str, cost: CostComparison) -> None:
    rid = uuid.UUID(run_id)
    with session_scope() as db:
        db.execute(delete(CostEvaluationRow).where(CostEvaluationRow.evaluation_run_id == rid))
        for p in cost.plans:
            db.add(CostEvaluationRow(
                evaluation_run_id=rid, plan_id=uuid.UUID(p.plan_id), currency=p.currency, horizon_years=p.horizon_years,
                capex=p.capex, opex_annual=p.opex_annual, total_cost=p.total_cost, cost_per_tonne=p.cost_per_tonne,
                breakdown=p.breakdown, technical_metrics=p.technical_metrics, complete=p.complete,
                missing_items=p.missing_items, rank=p.rank,
            ))


def save_recommendation(run_id: str, rec: Recommendation) -> None:
    rid = uuid.UUID(run_id)
    with session_scope() as db:
        db.execute(delete(RecommendationRow).where(RecommendationRow.evaluation_run_id == rid))
        db.add(RecommendationRow(
            evaluation_run_id=rid, outcome=rec.outcome,
            recommended_plan_id=uuid.UUID(rec.recommended_plan_id) if rec.recommended_plan_id else None,
            rationale=rec.rationale, rejected=[r.model_dump(mode="json") for r in rec.rejected],
            savings=[s.model_dump(mode="json") for s in rec.savings], strengths=rec.strengths,
            uncertainties=rec.uncertainties, narrative=rec.narrative, narrative_source=rec.narrative_source,
        ))
