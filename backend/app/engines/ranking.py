"""Deterministic ranking of eligible plans and selection of the recommendation."""

from __future__ import annotations

from app.agents.schemas.compliance import GateResult
from app.agents.schemas.cost import CostComparison, PlanCostEvaluation
from app.agents.schemas.decision import Recommendation, RejectedPlan, Saving
from app.agents.schemas.preferences import EvaluationPreferences, TieBreaker

_METRIC_FOR_PARAM = {
    "annual_production_capacity": "annual_production_capacity_tpa",
    "water_consumption": "water_consumption_kld",
    "energy_requirement": "energy_requirement_kw",
    "workforce_total": "workforce_total",
    "mine_life": "mine_life_years",
    "lease_area": "lease_area_ha",
}


def _tb_value(p: PlanCostEvaluation, tb: TieBreaker) -> float | None:
    key = _METRIC_FOR_PARAM.get(tb.parameter_key, tb.parameter_key)
    v = p.technical_metrics.get(key)
    return float(v) if isinstance(v, (int, float)) else None


def rank_plans(evaluations: list[PlanCostEvaluation], prefs: EvaluationPreferences) -> CostComparison:
    complete = [e for e in evaluations if e.complete and e.total_cost is not None]
    complete.sort(key=lambda e: (e.total_cost, e.plan_name))
    tied: list[str] = []
    tie_expl = None
    if complete:
        cheapest = complete[0].total_cost or 0.0
        limit = cheapest * (1 + prefs.cost_tie_tolerance_pct / 100)
        tie_group = [e for e in complete if (e.total_cost or 0) <= limit]
        if len(tie_group) > 1:
            tied = [e.plan_id for e in tie_group]

            def tb_key(e: PlanCostEvaluation):
                key = []
                for tb in prefs.tie_breakers:
                    v = _tb_value(e, tb)
                    # Missing values sort last regardless of direction.
                    key.append((v is None, (-v if tb.direction == "desc" else v) if v is not None else 0.0))
                return (*key, e.total_cost, e.plan_name)

            tie_group.sort(key=tb_key)
            rest = [e for e in complete if e not in tie_group]
            complete = tie_group + rest
            tie_expl = (
                f"{len(tie_group)} plans are within {prefs.cost_tie_tolerance_pct:g}% of the lowest total cost; "
                "ordered by tie-breakers: "
                + ", ".join(f"{tb.parameter_key} ({'higher' if tb.direction == 'desc' else 'lower'} is better)" for tb in prefs.tie_breakers)
            )
    for i, e in enumerate(complete, start=1):
        e.rank = i
    ordered = complete + [e for e in evaluations if not e.complete]
    computed_rule = (
        f"capex + annual opex × {'annuity factor' if prefs.discount_rate_pct else 'years'} over a common "
        f"{prefs.horizon_years:g}-year horizon"
        + (f" at {prefs.discount_rate_pct:g}% discount rate" if prefs.discount_rate_pct else " (undiscounted)")
    )
    if prefs.cost_basis == "stated_total":
        basis = (f"Total cost = each plan's own stated total project cost, in {prefs.currency} "
                 f"(where a plan states none: {computed_rule}).")
    else:
        basis = f"Total cost = {computed_rule}, in {prefs.currency} (where no breakdown is given: the plan's stated total)."
    return CostComparison(currency=prefs.currency, horizon_years=prefs.horizon_years, discount_rate_pct=prefs.discount_rate_pct,
                          plans=ordered, ranking_basis=basis, tied_plan_ids=tied, tie_break_explanation=tie_expl)


def _fmt_money(amount: float, currency: str) -> str:
    if currency == "INR":
        return f"₹{amount / 1e7:,.2f} crore"
    return f"{currency} {amount:,.0f}"


def select_recommendation(
    plan_names: dict[str, str],
    gate: GateResult,
    cost: CostComparison | None,
) -> Recommendation:
    rejected = [
        RejectedPlan(plan_id=pid, plan_name=plan_names.get(pid, pid), stage="compliance", reasons=reasons)
        for pid, reasons in gate.ineligible.items()
    ]
    if not gate.eligible_plan_ids:
        return Recommendation(
            outcome="NO_ELIGIBLE_PLAN",
            rationale="No mining plan satisfied every applicable mandatory requirement. No plan can be recommended.",
            rejected=rejected,
            uncertainties=["Plans marked INSUFFICIENT_INFORMATION may become eligible if the missing evidence is supplied."]
            if any("insufficient evidence" in r for p in rejected for r in p.reasons) else [],
        )
    assert cost is not None, "cost comparison required when eligible plans exist"
    ranked = [p for p in cost.plans if p.rank is not None]
    incomplete = [p for p in cost.plans if not p.complete]
    uncertainties = [
        f"{p.plan_name} is compliant but its cost could not be computed ({'; '.join(p.missing_items)}). "
        "It was not ranked and could be cheaper than the recommended plan."
        for p in incomplete
    ]
    for p in incomplete:
        rejected.append(RejectedPlan(plan_id=p.plan_id, plan_name=p.plan_name, stage="cost", reasons=p.missing_items or ["Cost data incomplete"]))
    if not ranked:
        return Recommendation(
            outcome="INSUFFICIENT_COST_DATA",
            rationale="Eligible plans exist, but none has complete cost information, so the most cost-effective plan cannot be determined.",
            rejected=rejected,
            uncertainties=uncertainties,
        )
    best = ranked[0]
    if len({p.cost_basis for p in ranked}) > 1:
        uncertainties.append("Ranked plans use different cost bases (some computed from capex + opex over the common "
                             "horizon, some from the plan's own stated total). Confirm the totals are comparable.")
    savings = []
    for other in ranked[1:]:
        diff = (other.total_cost or 0) - (best.total_cost or 0)
        savings.append(Saving(vs_plan_id=other.plan_id, vs_plan_name=other.plan_name, amount=diff,
                              pct=round(100 * diff / other.total_cost, 2) if other.total_cost else 0.0))
        rejected.append(RejectedPlan(plan_id=other.plan_id, plan_name=other.plan_name, stage="ranking",
                                     reasons=[f"Compliant, but total cost {_fmt_money(other.total_cost or 0, cost.currency)} is "
                                              f"{_fmt_money(diff, cost.currency)} higher than {best.plan_name}"
                                              + (" (tie resolved by technical criteria)" if other.plan_id in cost.tied_plan_ids else "")]))
    rationale = (
        f"{best.plan_name} satisfies every applicable mandatory requirement and has the lowest total cost among "
        f"eligible plans with complete cost data ({_fmt_money(best.total_cost or 0, cost.currency)}). {cost.ranking_basis}"
    )
    if best.plan_id in cost.tied_plan_ids and cost.tie_break_explanation:
        rationale += " " + cost.tie_break_explanation
    return Recommendation(
        outcome="RECOMMENDED",
        recommended_plan_id=best.plan_id,
        recommended_plan_name=best.plan_name,
        rationale=rationale,
        rejected=rejected,
        savings=savings,
        uncertainties=uncertainties,
    )
