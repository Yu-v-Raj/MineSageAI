"""Typed shared state for the LangGraph evaluation workflow."""

from __future__ import annotations

import operator
from typing import Annotated, TypedDict

from app.agents.schemas.compliance import GateResult, PlanComplianceReport
from app.agents.schemas.cost import CostComparison
from app.agents.schemas.decision import Recommendation
from app.agents.schemas.plan import PlanProfile
from app.agents.schemas.preferences import EvaluationPreferences
from app.agents.schemas.regulatory import RegulatoryContext


def merge_dicts(a: dict, b: dict) -> dict:
    return {**(a or {}), **(b or {})}


class EvaluationState(TypedDict, total=False):
    # Inputs (set by the runner)
    run_id: str
    project_id: str
    knowledge_base_id: str
    plan_ids: list[str]
    preferences: EvaluationPreferences
    resume: bool

    # Orchestrator
    plan_names: dict[str, str]
    plan_documents: dict[str, str]
    fatal_error: str | None

    # Agent outputs
    regulatory_context: RegulatoryContext
    plan_profiles: Annotated[dict[str, PlanProfile], merge_dicts]
    extraction_failures: Annotated[dict[str, str], merge_dicts]
    compliance: dict[str, PlanComplianceReport]
    gate: GateResult
    cost: CostComparison | None
    recommendation: Recommendation

    # Accumulated across (possibly parallel) nodes
    warnings: Annotated[list[str], operator.add]
