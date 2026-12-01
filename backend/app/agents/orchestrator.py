"""Agent 1 — Orchestrator. Deterministic: validates inputs/outputs and applies the compliance gate.

The orchestrator never produces compliance findings of its own. Its only "findings" are corrective downgrades
(e.g. a missing result becomes INSUFFICIENT_INFORMATION) so that gaps can never be mistaken for passes.
"""

from __future__ import annotations

from app.agents.schemas.compliance import ComplianceResult, ComplianceStatus, GateResult, PlanComplianceReport
from app.agents.schemas.regulatory import RegulatoryContext
from app.engines.compliance import summarize
from app.engines.gate import apply_compliance_gate


class Orchestrator:
    name = "orchestrator"

    STAGES = [
        "initialize",
        "regulatory_research",
        "document_analysis",
        "compliance_scrutiny",
        "compliance_gate",
        "technical_cost_evaluation",
        "decision_recommendation",
        "finalize",
    ]

    @staticmethod
    def validate_compliance(
        plan_ids: list[str],
        context: RegulatoryContext,
        reports: dict[str, PlanComplianceReport],
        extraction_failures: dict[str, str],
    ) -> tuple[dict[str, PlanComplianceReport], list[str]]:
        """Ensure every (plan, provision) pair has exactly one result and PASS results are evidenced."""
        issues: list[str] = []
        fixed: dict[str, PlanComplianceReport] = {}
        for pid in plan_ids:
            report = reports.get(pid)
            results: dict[str, ComplianceResult] = {}
            if report:
                for r in report.results:
                    if r.provision_id in results:
                        issues.append(f"Duplicate result for {r.requirement_code} on plan {pid}; first kept.")
                        continue
                    if r.status == ComplianceStatus.PASS and r.method == "llm" and not any(e.verified for e in r.evidence):
                        issues.append(f"{r.requirement_code} on plan {pid}: PASS without verified evidence downgraded.")
                        r = r.model_copy(update={"status": ComplianceStatus.INSUFFICIENT_INFORMATION, "needs_review": True,
                                                 "reasoning": "PASS without verified evidence was downgraded by the orchestrator. " + r.reasoning})
                    if r.status == ComplianceStatus.PASS and r.method == "deterministic" and r.extracted_value is None:
                        issues.append(f"{r.requirement_code} on plan {pid}: deterministic PASS without a value downgraded.")
                        r = r.model_copy(update={"status": ComplianceStatus.INSUFFICIENT_INFORMATION, "needs_review": True})
                    results[r.provision_id] = r
            for prov in context.provisions:
                if prov.id not in results:
                    reason = (f"Plan could not be analysed ({extraction_failures[pid]})" if pid in extraction_failures
                              else "No result was produced for this requirement")
                    if pid not in extraction_failures:
                        issues.append(f"Missing result for {prov.requirement_code} on plan {pid}.")
                    results[prov.id] = ComplianceResult(
                        plan_id=pid, provision_id=prov.id, requirement_code=prov.requirement_code,
                        status=ComplianceStatus.INSUFFICIENT_INFORMATION, method="orchestrator", mandatory=prov.mandatory,
                        reasoning=f"{reason}; recorded as insufficient information.", needs_review=pid not in extraction_failures,
                    )
            ordered = [results[p.id] for p in context.provisions if p.id in results]
            fixed[pid] = summarize(pid, ordered)
        return fixed, issues

    @staticmethod
    def gate(plan_ids: list[str], reports: dict[str, PlanComplianceReport], extraction_failures: dict[str, str]) -> GateResult:
        return apply_compliance_gate(plan_ids, reports, extraction_failures)
