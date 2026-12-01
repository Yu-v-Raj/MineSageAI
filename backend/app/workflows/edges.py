"""Routing functions — the orchestrator's enforced transitions."""

from __future__ import annotations

from app.workflows.state import EvaluationState


def after_initialize(state: EvaluationState) -> list[str] | str:
    if state.get("fatal_error"):
        return "finalize"
    # Fan out: regulatory research and plan analysis have no dependency on each other.
    return ["regulatory_research", "document_analysis"]


def after_validate_inputs(state: EvaluationState) -> str:
    return "finalize" if state.get("fatal_error") else "compliance_scrutiny"


def after_compliance(state: EvaluationState) -> str:
    return "finalize" if state.get("fatal_error") else "compliance_gate"


def after_gate(state: EvaluationState) -> str:
    """The compliance gate: cost evaluation only ever sees eligible plans."""
    if state.get("fatal_error"):
        return "finalize"
    gate = state["gate"]
    return "technical_cost_evaluation" if gate.eligible_plan_ids else "decision_recommendation"


def after_cost(state: EvaluationState) -> str:
    return "finalize" if state.get("fatal_error") else "decision_recommendation"
