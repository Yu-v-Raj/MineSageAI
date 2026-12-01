"""Agent 5 — Technical & Cost Evaluation. Numbers are computed by `engines.cost`/`engines.ranking`; the LLM only comments."""

from __future__ import annotations

import json

from pydantic import BaseModel

from app.agents.prompts import COST_COMMENTARY_SYSTEM
from app.agents.schemas.cost import CostComparison
from app.agents.schemas.plan import PlanProfile
from app.agents.schemas.preferences import EvaluationPreferences
from app.core.logging import get_logger
from app.engines.cost import evaluate_plan_cost
from app.engines.ranking import rank_plans
from app.llm.base import LLMError, LLMProvider
from app.llm.retry import call_with_retry

log = get_logger(__name__)


class _Commentary(BaseModel):
    commentary: str


class TechnicalCostEvaluationAgent:
    name = "technical_cost_evaluation"

    def __init__(self, llm: LLMProvider):
        self.llm = llm

    def evaluate(self, eligible_profiles: list[PlanProfile], prefs: EvaluationPreferences, warnings: list[str] | None = None) -> CostComparison:
        warnings = warnings if warnings is not None else []
        evaluations = [evaluate_plan_cost(p, prefs) for p in eligible_profiles]
        comparison = rank_plans(evaluations, prefs)
        if len(eligible_profiles) >= 1 and self.llm.is_configured():
            facts = {
                "currency": comparison.currency,
                "basis": comparison.ranking_basis,
                "plans": [p.model_dump(include={"plan_name", "capex", "opex_annual", "total_cost", "cost_per_tonne",
                                                "technical_metrics", "complete", "missing_items", "rank"}) for p in comparison.plans],
            }
            try:
                out = call_with_retry(lambda: self.llm.generate_structured(
                    system=COST_COMMENTARY_SYSTEM, prompt="FACTS (JSON):\n" + json.dumps(facts, default=str), schema=_Commentary))
                comparison.commentary = out.commentary
            except LLMError as exc:
                warnings.append(f"Cost commentary unavailable: {exc}")
                log.warning("Cost commentary failed: %s", exc)
        return comparison
