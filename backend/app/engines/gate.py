"""The mandatory compliance gate. Deterministic and never bypassed."""

from __future__ import annotations

from app.agents.schemas.compliance import ComplianceStatus, GateResult, PlanComplianceReport


def apply_compliance_gate(
    plan_ids: list[str],
    reports: dict[str, PlanComplianceReport],
    extraction_failures: dict[str, str] | None = None,
) -> GateResult:
    extraction_failures = extraction_failures or {}
    eligible: list[str] = []
    ineligible: dict[str, list[str]] = {}
    for pid in plan_ids:
        reasons: list[str] = []
        if pid in extraction_failures:
            reasons.append(f"Plan document could not be analysed: {extraction_failures[pid]}")
        report = reports.get(pid)
        if report is None:
            reasons.append("No compliance report was produced for this plan.")
        else:
            if not report.results:
                reasons.append("No applicable requirements were evaluated.")
            for r in report.results:
                if not r.mandatory or r.status == ComplianceStatus.NOT_APPLICABLE:
                    continue
                if r.status == ComplianceStatus.FAIL:
                    reasons.append(f"{r.requirement_code}: mandatory requirement violated")
                elif r.status == ComplianceStatus.INSUFFICIENT_INFORMATION:
                    reasons.append(f"{r.requirement_code}: insufficient evidence for a mandatory requirement")
                elif r.status != ComplianceStatus.PASS:  # pragma: no cover - defensive
                    reasons.append(f"{r.requirement_code}: unexpected status {r.status}")
        if reasons:
            ineligible[pid] = reasons
        else:
            eligible.append(pid)
    return GateResult(eligible_plan_ids=eligible, ineligible=ineligible)
