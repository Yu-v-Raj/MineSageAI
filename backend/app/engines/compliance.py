"""Deterministic compliance checks. No LLM involvement: these functions decide numeric and boolean requirements."""

from __future__ import annotations

from app.agents.schemas.compliance import ComplianceResult, ComplianceStatus, EvidenceItem, PlanComplianceReport
from app.agents.schemas.plan import ExtractedField, FieldStatus, PlanProfile
from app.agents.schemas.regulatory import ApplicabilityCondition, ProvisionRecord
from app.engines import units
from app.engines.parameters import get_parameter

EPS = 1e-9

COMPARATOR_TEXT = {
    "lte": "≤",
    "lt": "<",
    "gte": "≥",
    "gt": ">",
    "eq": "=",
    "between": "between",
    "is_true": "required",
}


def normalize_threshold(value: float, unit: str | None, parameter_key: str, currency: str = "INR", exchange_rates: dict[str, float] | None = None) -> float:
    param = get_parameter(parameter_key)
    if param is None:
        raise units.UnitError(f"Unknown parameter {parameter_key!r}")
    if param.dimension == "currency":
        return units.to_currency(value, unit or currency, currency, exchange_rates)
    if param.dimension in ("percent", "count") and not unit:
        return value
    if not unit:
        raise units.UnitError(f"Threshold for {parameter_key} has no unit")
    converted, _ = units.to_canonical(value, unit, param.dimension)
    return converted


def compare(value: float, comparator: str, threshold: float, threshold_max: float | None = None) -> bool:
    tol = EPS * max(1.0, abs(threshold))
    if comparator == "lte":
        return value <= threshold + tol
    if comparator == "lt":
        return value < threshold - tol
    if comparator == "gte":
        return value >= threshold - tol
    if comparator == "gt":
        return value > threshold + tol
    if comparator == "eq":
        return abs(value - threshold) <= tol
    if comparator == "between":
        if threshold_max is None:
            raise ValueError("between requires threshold_value_max")
        return threshold - tol <= value <= threshold_max + tol
    raise ValueError(f"Unsupported numeric comparator {comparator!r}")


def _field_evidence(profile: PlanProfile, f: ExtractedField) -> list[EvidenceItem]:
    if not f.supporting_text:
        return []
    return [EvidenceItem(document=profile.document_name, page=f.page, quote=f.supporting_text, verified=f.status == FieldStatus.extracted)]


def _value_dict(f: ExtractedField) -> dict:
    return {
        "parameter_key": f.parameter_key,
        "raw_value": f.value_number if f.value_number is not None else (f.value_bool if f.value_bool is not None else f.value_text),
        "raw_unit": f.unit,
        "normalized_value": f.normalized_value if f.normalized_value is not None else f.value_bool,
        "normalized_unit": f.normalized_unit,
        "status": f.status.value,
        "page": f.page,
    }


def evaluate_applicability(cond: ApplicabilityCondition | None, profile: PlanProfile) -> tuple[bool | None, str]:
    """Returns (applies, explanation). None = could not be determined (treated as applicable + review)."""
    if cond is None:
        return True, "Provision applies unconditionally."
    param = get_parameter(cond.parameter_key)
    f = profile.field(cond.parameter_key)
    if param is None:
        return None, f"Applicability parameter {cond.parameter_key!r} is not in the catalogue."
    if f is None or not f.usable:
        return None, f"Applicability depends on {param.label}, which is not available in the plan."
    if cond.comparator == "is_true" or isinstance(cond.value, bool):
        if f.value_bool is None:
            return None, f"Applicability depends on {param.label}, which is not stated as yes/no."
        expected = bool(cond.value) if cond.comparator != "is_true" else True
        applies = f.value_bool == expected
        return applies, f"{param.label} is {'yes' if f.value_bool else 'no'}; provision applies when it is {'yes' if expected else 'no'}."
    try:
        threshold = normalize_threshold(float(cond.value), cond.unit, cond.parameter_key)
    except units.UnitError as exc:
        return None, f"Applicability condition unit could not be normalised: {exc}"
    if f.normalized_value is None:
        return None, f"{param.label} has no normalised value."
    applies = compare(f.normalized_value, cond.comparator, threshold)
    return applies, (
        f"Provision applies when {param.label} {COMPARATOR_TEXT[cond.comparator]} {threshold:g} {f.normalized_unit}; "
        f"plan states {f.normalized_value:g} {f.normalized_unit} → {'applies' if applies else 'does not apply'}."
    )


def evaluate_deterministic(
    provision: ProvisionRecord,
    profile: PlanProfile,
    currency: str = "INR",
    exchange_rates: dict[str, float] | None = None,
) -> ComplianceResult:
    """Evaluate a numeric/boolean provision. Caller must ensure provision.parameter_key is catalogued."""
    param = get_parameter(provision.parameter_key)
    assert param is not None
    base = dict(
        plan_id=profile.plan_id,
        provision_id=provision.id,
        requirement_code=provision.requirement_code,
        method="deterministic",
        mandatory=provision.mandatory,
    )
    f = profile.field(param.key)
    if f is None or f.status == FieldStatus.missing:
        return ComplianceResult(**base, status=ComplianceStatus.INSUFFICIENT_INFORMATION,
                                reasoning=f"The plan does not state {param.label}; compliance cannot be demonstrated.")
    if f.status != FieldStatus.extracted:
        return ComplianceResult(**base, status=ComplianceStatus.INSUFFICIENT_INFORMATION, needs_review=True,
                                extracted_value=_value_dict(f), evidence=_field_evidence(profile, f),
                                reasoning=f"{param.label} was found but its evidence is {f.status.value.replace('_', ' ')}"
                                          f"{': ' + f.note if f.note else ''}. A verified value is required.")

    evidence = _field_evidence(profile, f)
    if provision.comparator == "is_true" or param.value_type == "boolean":
        if f.value_bool is None:
            return ComplianceResult(**base, status=ComplianceStatus.INSUFFICIENT_INFORMATION, extracted_value=_value_dict(f),
                                    evidence=evidence, reasoning=f"{param.label} is not stated as present/absent.")
        ok = f.value_bool is True
        return ComplianceResult(**base, status=ComplianceStatus.PASS if ok else ComplianceStatus.FAIL,
                                extracted_value=_value_dict(f), evidence=evidence, confidence=f.confidence,
                                threshold={"comparator": "is_true", "required": True},
                                reasoning=f"{param.label} is required; the plan {'provides' if ok else 'states it is not provided'} (page {f.page}).")

    if provision.comparator is None or provision.threshold_value is None:
        return ComplianceResult(**base, status=ComplianceStatus.INSUFFICIENT_INFORMATION, needs_review=True,
                                extracted_value=_value_dict(f), evidence=evidence,
                                reasoning="The approved provision has no structured threshold; manual review required.")
    try:
        thr = normalize_threshold(provision.threshold_value, provision.unit, param.key, currency, exchange_rates)
        thr_max = (normalize_threshold(provision.threshold_value_max, provision.unit, param.key, currency, exchange_rates)
                   if provision.threshold_value_max is not None else None)
    except units.UnitError as exc:
        return ComplianceResult(**base, status=ComplianceStatus.INSUFFICIENT_INFORMATION, needs_review=True,
                                extracted_value=_value_dict(f), evidence=evidence,
                                reasoning=f"Threshold unit could not be normalised ({exc}); manual review required.")
    if f.normalized_value is None:
        return ComplianceResult(**base, status=ComplianceStatus.INSUFFICIENT_INFORMATION, needs_review=True,
                                extracted_value=_value_dict(f), evidence=evidence,
                                reasoning=f"{param.label} could not be normalised to {f.normalized_unit or 'a canonical unit'}.")

    unit_label = units.CANONICAL[param.dimension] if param.dimension != "currency" else currency
    threshold = {"comparator": provision.comparator, "value": thr, "value_max": thr_max, "unit": unit_label,
                 "original_value": provision.threshold_value, "original_unit": provision.unit}
    ok = compare(f.normalized_value, provision.comparator, thr, thr_max)
    rule = (f"{thr:g}–{thr_max:g} {unit_label}" if provision.comparator == "between"
            else f"{COMPARATOR_TEXT[provision.comparator]} {thr:g} {unit_label}")
    return ComplianceResult(
        **base,
        status=ComplianceStatus.PASS if ok else ComplianceStatus.FAIL,
        extracted_value=_value_dict(f),
        threshold=threshold,
        evidence=evidence,
        confidence=f.confidence,
        reasoning=(f"Requirement: {param.label} {rule}. Plan states {f.normalized_value:g} {unit_label} "
                   f"(page {f.page}). {'Satisfied' if ok else 'Violated'} by deterministic comparison."),
    )


def summarize(plan_id: str, results: list[ComplianceResult]) -> PlanComplianceReport:
    counts = {s.value: 0 for s in ComplianceStatus}
    mandatory_counts = {s.value: 0 for s in ComplianceStatus}
    for r in results:
        counts[r.status.value] += 1
        if r.mandatory:
            mandatory_counts[r.status.value] += 1
    if mandatory_counts["FAIL"]:
        overall = "NON_COMPLIANT"
    elif mandatory_counts["INSUFFICIENT_INFORMATION"]:
        overall = "INCOMPLETE"
    else:
        overall = "COMPLIANT"
    applicable = len(results) - counts["NOT_APPLICABLE"]
    pct = round(100 * counts["PASS"] / applicable, 1) if applicable else None
    return PlanComplianceReport(plan_id=plan_id, results=results, overall_status=overall, counts=counts,
                                mandatory_counts=mandatory_counts, compliance_percentage=pct)
