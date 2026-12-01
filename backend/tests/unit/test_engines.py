"""Unit tests for deterministic engines: units, evidence, compliance, gate, cost, ranking, conflicts."""

from __future__ import annotations

import pytest

from app.agents.schemas.compliance import ComplianceResult, ComplianceStatus
from app.agents.schemas.plan import ExtractedField, FieldStatus, PlanProfile
from app.agents.schemas.preferences import EvaluationPreferences, TieBreaker
from app.agents.schemas.regulatory import ApplicabilityCondition, ProvisionRecord
from app.engines import units
from app.engines.compliance import compare, evaluate_applicability, evaluate_deterministic, summarize
from app.engines.conflicts import detect_conflicts
from app.engines.cost import annuity_factor, evaluate_plan_cost
from app.engines.evidence import verify_quote
from app.engines.gate import apply_compliance_gate
from app.engines.ranking import rank_plans, select_recommendation


# ---------------------------------------------------------------- helpers
def field(key, value=None, unit=None, norm=None, norm_unit=None, status=FieldStatus.extracted, b=None, text=None):
    return ExtractedField(parameter_key=key, value_number=value, unit=unit, normalized_value=norm if norm is not None else value,
                          normalized_unit=norm_unit, value_bool=b, value_text=text, page=1, supporting_text=f"{key} stated",
                          confidence=0.9, status=status)


def profile(pid="P1", name="Plan 1", **fields):
    return PlanProfile(plan_id=pid, plan_name=name, document_name=f"{name}.pdf", fields=dict(fields))


def prov(code="REG-001", **kw):
    base = dict(id=code, requirement_code=code, title="t", exact_text="x", category="safety", mandatory=True,
                requirement_type="numeric_threshold", document_id="d", document_title="Doc")
    base.update(kw)
    return ProvisionRecord(**base)


# ---------------------------------------------------------------- units
class TestUnits:
    def test_length_and_area_conversions(self):
        assert units.to_canonical(2, "km", "length") == (2000, "m")
        assert units.to_canonical(10000, "sq m", "area") == (1, "ha")
        assert units.to_canonical(1, "m3/day", "volume_rate") == (1, "KLD")
        assert units.to_canonical(1, "MTPA", "mass_rate") == (1_000_000, "tpa")

    def test_unit_spellings_and_bracketed_aliases(self):
        assert units.to_canonical(80, "kilolitres/day", "volume_rate") == (80, "KLD")
        assert units.to_canonical(95, "kilolitres/day (kL/day)", "volume_rate") == (95, "KLD")
        assert units.to_canonical(0.5, "million tonnes/year", "mass_rate") == (500000, "tpa")
        assert units.to_canonical(45, "personnel", "count") == (45, "count")
        with pytest.raises(units.UnitError):
            units.to_canonical(1, "furlongs (fl)", "length")

    def test_dimension_mismatch_raises(self):
        with pytest.raises(units.UnitError):
            units.to_canonical(5, "ha", "length")

    def test_unknown_unit_raises(self):
        with pytest.raises(units.UnitError):
            units.to_canonical(5, "furlongs", "length")

    def test_indian_currency_scales(self):
        assert units.to_currency(12, "INR crore") == 120_000_000
        assert units.to_currency(50, "lakh") == 5_000_000
        assert units.to_currency(1, "₹ crore") == 10_000_000

    def test_foreign_currency_requires_rate(self):
        with pytest.raises(units.UnitError):
            units.to_currency(1, "USD million")
        assert units.to_currency(1, "USD million", exchange_rates={"USD": 83.0}) == 83_000_000

    def test_recurring_amounts(self):
        assert units.to_currency(4.6, "INR crore/year", annual=True) == pytest.approx(4.6e7)
        assert units.to_currency(4.6, "crore per annum", annual=True) == pytest.approx(4.6e7)
        assert units.to_currency(1, "lakh per month", annual=True) == pytest.approx(12e5)
        assert units.to_currency(4.6, "INR crore", annual=True) == pytest.approx(4.6e7)
        with pytest.raises(units.UnitError):
            units.to_currency(7.4, "INR crore/year")  # recurring unit on a one-off amount is not guessed

    def test_ambiguous_currency_rejected(self):
        with pytest.raises(units.UnitError):
            units.parse_currency_unit("million")


# ---------------------------------------------------------------- evidence
class TestEvidence:
    def test_exact_and_whitespace_tolerant(self):
        src = "Rule 1. The height of any bench\nshall not exceed 6 metres."
        assert verify_quote("The height of any bench shall not exceed 6 metres.", src)

    def test_paraphrase_rejected(self):
        src = "Rule 1. The height of any bench shall not exceed 6 metres."
        assert not verify_quote("Benches must be lower than six meters in height.", src)

    def test_numbers_must_match_exactly(self):
        src = "Water requirement\n80 kilolitres/day (kL/day)"
        assert verify_quote("Water requirment 80 kilolitres/day (kL/day)", src)  # word typo tolerated
        assert not verify_quote("Water requirement 90 kilolitres/day (kL/day)", src)  # figure changed

    def test_garbled_rupee_symbol(self):
        src = "Estimated total project cost\nI12.00 crore\nOPEX | I4.60 crore/year"
        assert verify_quote("Estimated total project cost ₹12.00 crore", src)
        assert verify_quote("Rs. 4.60 crore/year", src) and verify_quote("INR 12.00 crore", src)
        assert not verify_quote("₹13.00 crore", src)

    def test_fabricated_rejected(self):
        assert not verify_quote("The plan guarantees perfect compliance with every rule.", "Lease area: 20 hectares")


# ---------------------------------------------------------------- compliance
class TestCompliance:
    def test_compare_operators(self):
        assert compare(6, "lte", 6) and not compare(6.01, "lte", 6)
        assert compare(7.5, "gte", 7.5) and not compare(7.4, "gte", 7.5)
        assert compare(5, "between", 4, 6) and not compare(7, "between", 4, 6)

    def test_numeric_pass_and_fail_with_unit_conversion(self):
        p = prov(parameter_key="max_bench_height", comparator="lte", threshold_value=6, unit="metres")
        ok = evaluate_deterministic(p, profile(max_bench_height=field("max_bench_height", 5, "m", 5, "m")))
        bad = evaluate_deterministic(p, profile(max_bench_height=field("max_bench_height", 800, "cm", 8, "m")))
        assert ok.status == ComplianceStatus.PASS
        assert bad.status == ComplianceStatus.FAIL
        assert bad.threshold["value"] == 6

    def test_missing_value_is_insufficient_not_fail(self):
        p = prov(parameter_key="water_consumption", comparator="lte", threshold_value=300, unit="KLD")
        r = evaluate_deterministic(p, profile())
        assert r.status == ComplianceStatus.INSUFFICIENT_INFORMATION

    def test_unverified_value_never_passes(self):
        p = prov(parameter_key="water_consumption", comparator="lte", threshold_value=300, unit="KLD")
        r = evaluate_deterministic(p, profile(water_consumption=field("water_consumption", 100, "KLD", status=FieldStatus.unverified)))
        assert r.status == ComplianceStatus.INSUFFICIENT_INFORMATION and r.needs_review

    def test_boolean_requirement(self):
        p = prov(parameter_key="environmental_management_plan", comparator="is_true", requirement_type="boolean_requirement")
        assert evaluate_deterministic(p, profile(environmental_management_plan=field("environmental_management_plan", b=True))).status == ComplianceStatus.PASS
        assert evaluate_deterministic(p, profile(environmental_management_plan=field("environmental_management_plan", b=False))).status == ComplianceStatus.FAIL

    def test_applicability(self):
        cond = ApplicabilityCondition(parameter_key="lease_area", comparator="gt", value=5, unit="ha")
        applies, _ = evaluate_applicability(cond, profile(lease_area=field("lease_area", 20, "ha", 20, "ha")))
        assert applies is True
        applies, _ = evaluate_applicability(cond, profile(lease_area=field("lease_area", 2, "ha", 2, "ha")))
        assert applies is False
        applies, _ = evaluate_applicability(cond, profile())
        assert applies is None  # unknown -> treated as applicable by the agent

    def test_completeness_groups(self):
        from app.engines.compliance import evaluate_completeness

        p = prov(requirement_type="completeness_check", required_parameters=[["annual_production_capacity"], ["total_project_cost", "capex"]])
        full = profile(annual_production_capacity=field("annual_production_capacity", 1e5, "tpa"), capex=field("capex", 8, "INR crore", 8e7))
        assert evaluate_completeness(p, full).status == ComplianceStatus.PASS
        partial = profile(annual_production_capacity=field("annual_production_capacity", 1e5, "tpa"))
        r = evaluate_completeness(p, partial)
        assert r.status == ComplianceStatus.INSUFFICIENT_INFORMATION and "Capital expenditure" in r.reasoning

    def test_summary_overall_status(self):
        def r(code, status, mandatory=True):
            return ComplianceResult(plan_id="P", provision_id=code, requirement_code=code, status=status, method="deterministic",
                                    mandatory=mandatory, reasoning="")
        assert summarize("P", [r("a", ComplianceStatus.PASS), r("b", ComplianceStatus.FAIL)]).overall_status == "NON_COMPLIANT"
        assert summarize("P", [r("a", ComplianceStatus.PASS), r("b", ComplianceStatus.INSUFFICIENT_INFORMATION)]).overall_status == "INCOMPLETE"
        s = summarize("P", [r("a", ComplianceStatus.PASS), r("b", ComplianceStatus.FAIL, mandatory=False), r("c", ComplianceStatus.NOT_APPLICABLE)])
        assert s.overall_status == "COMPLIANT"
        assert s.compliance_percentage == 50.0


# ---------------------------------------------------------------- gate
class TestGate:
    def _report(self, pid, *statuses, mandatory=True):
        return summarize(pid, [ComplianceResult(plan_id=pid, provision_id=f"r{i}", requirement_code=f"REG-{i}", status=s,
                                                method="deterministic", mandatory=mandatory, reasoning="")
                               for i, s in enumerate(statuses)])

    def test_gate_blocks_fail_and_insufficient(self):
        reports = {
            "A": self._report("A", ComplianceStatus.PASS, ComplianceStatus.NOT_APPLICABLE),
            "B": self._report("B", ComplianceStatus.PASS, ComplianceStatus.FAIL),
            "C": self._report("C", ComplianceStatus.PASS, ComplianceStatus.INSUFFICIENT_INFORMATION),
        }
        g = apply_compliance_gate(["A", "B", "C"], reports)
        assert g.eligible_plan_ids == ["A"]
        assert "violated" in g.ineligible["B"][0]
        assert "insufficient" in g.ineligible["C"][0]

    def test_non_mandatory_failure_does_not_block(self):
        g = apply_compliance_gate(["A"], {"A": self._report("A", ComplianceStatus.FAIL, mandatory=False)})
        assert g.eligible_plan_ids == ["A"]

    def test_extraction_failure_blocks(self):
        g = apply_compliance_gate(["A"], {"A": self._report("A", ComplianceStatus.PASS)}, {"A": "LLM down"})
        assert g.eligible_plan_ids == []

    def test_missing_report_blocks(self):
        assert apply_compliance_gate(["A"], {}).eligible_plan_ids == []


# ---------------------------------------------------------------- cost & ranking
def cost_profile(pid, name, capex_cr, opex_cr, capacity=100_000, water=200):
    f = {}
    if capex_cr is not None:
        f["capex"] = field("capex", capex_cr, "INR crore", capex_cr * 1e7, "INR")
    if opex_cr is not None:
        f["opex_annual"] = field("opex_annual", opex_cr, "INR crore", opex_cr * 1e7, "INR")
    f["annual_production_capacity"] = field("annual_production_capacity", capacity, "tpa", capacity, "tpa")
    f["water_consumption"] = field("water_consumption", water, "KLD", water, "KLD")
    return profile(pid, name, **f)


class TestCost:
    prefs = EvaluationPreferences(horizon_years=10)

    def test_total_cost_undiscounted(self):
        e = evaluate_plan_cost(cost_profile("A", "A", 8, 0.4), self.prefs)
        assert e.total_cost == pytest.approx(12e7)
        assert e.cost_per_tonne == pytest.approx(12e7 / 1_000_000)

    def test_discounting(self):
        assert annuity_factor(10, 0) == 10
        assert annuity_factor(10, 10) == pytest.approx(6.1446, rel=1e-3)

    def test_missing_cost_is_not_zero(self):
        e = evaluate_plan_cost(cost_profile("A", "A", 8, None), self.prefs)
        assert not e.complete and e.total_cost is None
        assert any("operating" in m.lower() for m in e.missing_items)

    def test_stated_total_fallback(self):
        p = cost_profile("A", "A", None, None)
        p.fields["total_project_cost"] = field("total_project_cost", 12, "INR crore", 12e7, "INR")
        e = evaluate_plan_cost(p, self.prefs)
        assert e.complete and e.cost_basis == "stated_total" and e.total_cost == pytest.approx(12e7)
        assert any("stated estimate" in n for n in e.notes)

    def test_stated_total_is_default_basis_with_cross_check(self):
        # Sample-plan pattern: stated total = capex + ONE year of opex (7.40 + 4.60 = 12.00).
        p = cost_profile("A", "A", 7.4, 4.6)
        p.fields["total_project_cost"] = field("total_project_cost", 12, "INR crore", 12e7, "INR")
        e = evaluate_plan_cost(p, self.prefs)
        assert e.cost_basis == "stated_total" and e.total_cost == pytest.approx(12e7)
        assert e.computed_total_cost == pytest.approx(53.4e7) and any("Cross-check" in n for n in e.notes)

    def test_computed_basis_preference(self):
        p = cost_profile("A", "A", 8, 0.4)
        p.fields["total_project_cost"] = field("total_project_cost", 15, "INR crore", 15e7, "INR")
        e = evaluate_plan_cost(p, EvaluationPreferences(horizon_years=10, cost_basis="computed"))
        assert e.cost_basis == "computed" and e.total_cost == pytest.approx(12e7) and any("differs" in n for n in e.notes)

    def test_opex_from_components(self):
        p = cost_profile("A", "A", 8, None)
        for k in ("labour_cost_annual", "maintenance_cost_annual", "environmental_cost_annual", "other_cost_annual"):
            p.fields[k] = field(k, 0.1, "INR crore", 0.1e7, "INR")
        e = evaluate_plan_cost(p, self.prefs)
        assert e.complete and e.opex_derived_from_components and e.total_cost == pytest.approx(12e7)

    def test_ranking_and_recommendation(self):
        from app.agents.schemas.compliance import GateResult

        evals = [evaluate_plan_cost(cost_profile("A", "Plan A", 8, 0.4), self.prefs),
                 evaluate_plan_cost(cost_profile("C", "Plan C", 7, 0.3), self.prefs)]
        comp = rank_plans(evals, self.prefs)
        assert [p.plan_id for p in comp.plans] == ["C", "A"]
        rec = select_recommendation({"A": "Plan A", "B": "Plan B", "C": "Plan C"},
                                    GateResult(eligible_plan_ids=["A", "C"], ineligible={"B": ["REG-001: mandatory requirement violated"]}), comp)
        assert rec.outcome == "RECOMMENDED" and rec.recommended_plan_id == "C"
        assert rec.savings[0].amount == pytest.approx(2e7)
        assert {r.plan_id for r in rec.rejected} == {"A", "B"}

    def test_tie_break_by_capacity(self):
        prefs = EvaluationPreferences(horizon_years=10, cost_tie_tolerance_pct=2,
                                      tie_breakers=[TieBreaker(parameter_key="annual_production_capacity", direction="desc")])
        evals = [evaluate_plan_cost(cost_profile("X", "X", 7, 0.3, capacity=100_000), prefs),
                 evaluate_plan_cost(cost_profile("Y", "Y", 7.1, 0.3, capacity=150_000), prefs)]
        comp = rank_plans(evals, prefs)
        assert comp.plans[0].plan_id == "Y" and set(comp.tied_plan_ids) == {"X", "Y"}

    def test_no_eligible(self):
        from app.agents.schemas.compliance import GateResult

        rec = select_recommendation({"A": "A"}, GateResult(eligible_plan_ids=[], ineligible={"A": ["x"]}), None)
        assert rec.outcome == "NO_ELIGIBLE_PLAN" and rec.recommended_plan_id is None

    def test_eligible_but_no_cost(self):
        from app.agents.schemas.compliance import GateResult

        comp = rank_plans([evaluate_plan_cost(cost_profile("A", "A", None, None), self.prefs)], self.prefs)
        rec = select_recommendation({"A": "A"}, GateResult(eligible_plan_ids=["A"], ineligible={}), comp)
        assert rec.outcome == "INSUFFICIENT_COST_DATA"


# ---------------------------------------------------------------- conflicts
def test_conflict_detection_picks_stricter():
    a = prov("REG-001", parameter_key="max_bench_height", comparator="lte", threshold_value=6, unit="m")
    b = prov("REG-002", parameter_key="max_bench_height", comparator="lte", threshold_value=500, unit="cm")
    c = prov("REG-003", parameter_key="max_bench_height", comparator="lte", threshold_value=6, unit="m")
    conflicts = detect_conflicts([a, b, c])
    assert len(conflicts) == 1
    assert conflicts[0].governing_provision_id == "REG-002"
    assert detect_conflicts([a, c]) == []
