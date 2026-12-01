from __future__ import annotations

from pydantic import BaseModel


class PlanCostEvaluation(BaseModel):
    plan_id: str
    plan_name: str
    currency: str
    horizon_years: float
    capex: float | None = None
    opex_annual: float | None = None
    opex_derived_from_components: bool = False
    total_cost: float | None = None
    cost_basis: str | None = None  # "computed" (capex + opex over horizon) | "stated_total" (plan's own estimate)
    stated_total_cost: float | None = None
    computed_total_cost: float | None = None
    cost_per_tonne: float | None = None
    breakdown: dict[str, float | None] = {}
    technical_metrics: dict[str, float | str | None] = {}
    complete: bool
    missing_items: list[str] = []
    notes: list[str] = []
    rank: int | None = None


class CostComparison(BaseModel):
    currency: str
    horizon_years: float
    discount_rate_pct: float
    plans: list[PlanCostEvaluation]
    ranking_basis: str
    tied_plan_ids: list[str] = []
    tie_break_explanation: str | None = None
    commentary: str | None = None
