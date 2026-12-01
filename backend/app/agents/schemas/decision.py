from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

Outcome = Literal["RECOMMENDED", "NO_ELIGIBLE_PLAN", "INSUFFICIENT_COST_DATA"]


class RejectedPlan(BaseModel):
    plan_id: str
    plan_name: str
    stage: Literal["compliance", "cost", "ranking"]
    reasons: list[str]


class Saving(BaseModel):
    vs_plan_id: str
    vs_plan_name: str
    amount: float
    pct: float


class Recommendation(BaseModel):
    outcome: Outcome
    recommended_plan_id: str | None = None
    recommended_plan_name: str | None = None
    rationale: str
    rejected: list[RejectedPlan] = []
    savings: list[Saving] = []
    strengths: list[str] = []
    uncertainties: list[str] = []
    narrative: str = ""
    narrative_source: Literal["llm", "template"] = "template"


class RecommendationNarrative(BaseModel):
    """LLM contract: prose only. The selection itself is computed deterministically."""

    narrative: str = Field(description="Explanatory report text grounded only in the supplied facts")
    strengths: list[str] = Field(default_factory=list, description="Technical strengths of the selected plan drawn from the supplied metrics")
