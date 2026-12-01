from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel, Field


class TieBreaker(BaseModel):
    parameter_key: str
    direction: Literal["asc", "desc"]


class EvaluationPreferences(BaseModel):
    currency: str = "INR"
    horizon_years: float = Field(default=10, gt=0, le=100, description="Common period over which opex is totalled")
    discount_rate_pct: float = Field(default=0, ge=0, le=50)
    cost_basis: Literal["stated_total", "computed"] = Field(
        default="stated_total",
        description="stated_total: rank on each plan's own estimated total cost (computed capex + opex × horizon shown as a "
                    "cross-check, and used only when a plan states no total). computed: rank on capex + annual opex over "
                    "the common horizon (stated total used only when no breakdown exists).")
    cost_tie_tolerance_pct: float = Field(default=2.0, ge=0, le=25)
    tie_breakers: list[TieBreaker] = [
        TieBreaker(parameter_key="annual_production_capacity", direction="desc"),
        TieBreaker(parameter_key="water_consumption", direction="asc"),
    ]
    exchange_rates: dict[str, float] = Field(default_factory=dict, description="Units of `currency` per 1 unit of foreign currency")
    evaluation_date: date | None = None
    notes: str = ""
