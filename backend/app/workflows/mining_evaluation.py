"""LangGraph assembly of the mining plan evaluation workflow (see docs/WORKFLOW_DOCUMENTATION.md)."""

from __future__ import annotations

from langgraph.graph import END, START, StateGraph

from app.workflows import edges, nodes
from app.workflows.state import EvaluationState


def build_graph():
    g = StateGraph(EvaluationState)
    g.add_node("initialize", nodes.initialize)
    g.add_node("regulatory_research", nodes.regulatory_research)
    g.add_node("document_analysis", nodes.document_analysis)
    g.add_node("validate_inputs", nodes.validate_inputs)
    g.add_node("compliance_scrutiny", nodes.compliance_scrutiny)
    g.add_node("compliance_gate", nodes.compliance_gate)
    g.add_node("technical_cost_evaluation", nodes.technical_cost_evaluation)
    g.add_node("decision_recommendation", nodes.decision_recommendation)
    g.add_node("finalize", nodes.finalize)

    g.add_edge(START, "initialize")
    g.add_conditional_edges("initialize", edges.after_initialize, ["regulatory_research", "document_analysis", "finalize"])
    g.add_edge(["regulatory_research", "document_analysis"], "validate_inputs")  # join barrier
    g.add_conditional_edges("validate_inputs", edges.after_validate_inputs, ["compliance_scrutiny", "finalize"])
    g.add_conditional_edges("compliance_scrutiny", edges.after_compliance, ["compliance_gate", "finalize"])
    g.add_conditional_edges("compliance_gate", edges.after_gate, ["technical_cost_evaluation", "decision_recommendation", "finalize"])
    g.add_conditional_edges("technical_cost_evaluation", edges.after_cost, ["decision_recommendation", "finalize"])
    g.add_conditional_edges("decision_recommendation", lambda s: "finalize", ["finalize"])
    g.add_edge("finalize", END)
    return g.compile()


_graph = None


def get_graph():
    global _graph
    if _graph is None:
        _graph = build_graph()
    return _graph


def mermaid() -> str:
    return get_graph().get_graph().draw_mermaid()
