"""Agent unit tests with the labelled fixture LLM (no database)."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pymupdf
import pytest

from app.agents.compliance_scrutiny import ComplianceScrutinyAgent, Excerpt
from app.agents.decision_recommendation import DecisionRecommendationAgent
from app.agents.document_analysis import DocumentAnalysisAgent, PlanDocumentContext
from app.agents.orchestrator import Orchestrator
from app.agents.regulatory_research import ProvisionCandidate, RegulatoryDocumentContext, RegulatoryResearchAgent
from app.agents.schemas.compliance import ComplianceStatus
from app.agents.schemas.plan import FieldStatus
from app.agents.schemas.preferences import EvaluationPreferences
from app.agents.schemas.regulatory import ProvisionRecord
from app.engines.gate import apply_compliance_gate
from app.llm.base import LLMError, LLMTransientError
from app.llm.retry import call_with_retry
from app.services import document_service
from tests.fixtures.documents import REGULATION_PAGES, make_pdf, plan_pages, regulation_pdf
from tests.fixtures.fixture_llm import FixtureLLMProvider

PREFS = EvaluationPreferences(horizon_years=10)


def pages_of(pdf: bytes, tmp_path: Path) -> dict[int, str]:
    f = tmp_path / "doc.pdf"
    f.write_bytes(pdf)
    return {p.page_number: p.text for p in document_service.extract_pdf(f).pages}


def to_records(accepted) -> list[ProvisionRecord]:
    return [ProvisionRecord(id=f"p{i}", requirement_code=f"REG-{i:03d}", document_id="d", document_title="Synthetic",
                            **p.model_dump(include={"title", "exact_text", "category", "mandatory", "requirement_type", "parameter_key",
                                                    "comparator", "threshold_value", "threshold_value_max", "unit", "applicability_text",
                                                    "applicability_condition"}))
            for i, p in enumerate(accepted, start=1)]


# ---------------------------------------------------------------- document pipeline
class TestDocumentPipeline:
    def test_pdf_extraction_and_chunking(self, tmp_path):
        pages = pages_of(regulation_pdf(), tmp_path)
        assert len(pages) == 2 and "Rule 1." in pages[1]
        chunks = document_service.chunk_pages([document_service.ExtractedPage(n, t) for n, t in pages.items()])
        assert {c.page_number for c in chunks} == {1, 2}
        assert any(c.section_ref and c.section_ref.lower().startswith(("chapter", "rule")) for c in chunks)

    def test_long_page_chunks_never_cross_pages(self):
        long = "Sentence number one is here. " * 200
        chunks = document_service.chunk_pages([document_service.ExtractedPage(1, long), document_service.ExtractedPage(2, "short page")])
        assert len(chunks) > 3 and all(len(c.text) <= document_service.CHUNK_CHARS for c in chunks)
        assert chunks[-1].page_number == 2 and chunks[-1].text == "short page"

    def test_upload_validation(self, tmp_path, monkeypatch):
        from app.core.config import get_settings

        monkeypatch.setattr(get_settings(), "storage_dir", tmp_path)
        with pytest.raises(document_service.UploadValidationError):
            document_service.validate_and_store("evil.exe", b"MZ....", "x")
        with pytest.raises(document_service.UploadValidationError):
            document_service.validate_and_store("fake.pdf", b"not a pdf", "x")
        stored = document_service.validate_and_store("../../etc/ok.pdf", make_pdf([["hello world"]]), "x")
        assert stored.path.parent == tmp_path / "x" and stored.file_name == "ok.pdf"

    def test_scanned_pdf_flags_ocr(self, tmp_path):
        doc = pymupdf.open()
        doc.new_page()  # blank page = no text layer
        f = tmp_path / "scan.pdf"
        f.write_bytes(doc.tobytes())
        res = document_service.extract_pdf(f)
        assert res.total_chars == 0
        if not document_service.ocr_available():
            assert res.ocr_required_pages == [1]


# ---------------------------------------------------------------- regulatory research
class TestRegulatoryResearch:
    def test_extracts_verified_provisions(self, tmp_path):
        agent = RegulatoryResearchAgent(FixtureLLMProvider())
        pages = pages_of(regulation_pdf(), tmp_path)
        out = agent.extract_provisions(RegulatoryDocumentContext("Synthetic", "Test", "v1", None, "reg.pdf"), pages)
        codes = {p.title for p in out.accepted}
        assert "Maximum bench height" in codes and len(out.accepted) == 6
        bench = next(p for p in out.accepted if p.parameter_key == "max_bench_height")
        assert bench.threshold_value == 6 and bench.comparator == "lte" and bench.page == 1
        advisory = next(p for p in out.accepted if "advisory" in p.title)
        assert advisory.mandatory is False

    def test_hallucinated_provision_rejected(self, tmp_path):
        agent = RegulatoryResearchAgent(FixtureLLMProvider())
        pages = pages_of(regulation_pdf(["HALLUCINATE trigger page"]), tmp_path)
        out = agent.extract_provisions(RegulatoryDocumentContext("Synthetic", "", "", None, "reg.pdf"), pages)
        assert all("blue" not in p.exact_text for p in out.accepted)
        assert any("not found verbatim" in r["reason"] for r in out.rejected)

    def test_bad_mapping_downgraded_to_qualitative(self):
        from app.agents.schemas.regulatory import ExtractedProvision

        agent = RegulatoryResearchAgent(FixtureLLMProvider())
        p = ExtractedProvision(title="x", exact_text="Benches shall not exceed 6 parsecs.", page=1, mandatory=True,
                               requirement_type="numeric_threshold", parameter_key="max_bench_height", comparator="lte",
                               threshold_value=6, unit="parsecs", confidence=0.9)
        ok, _ = agent._validate(p, {1: "Benches shall not exceed 6 parsecs."})
        assert ok and p.requirement_type == "qualitative" and p.ambiguous and "unit" in p.interpretation_notes

    def test_build_context_filters_and_conflicts(self):
        agent = RegulatoryResearchAgent(FixtureLLMProvider())
        mk = lambda i, **kw: ProvisionRecord(id=f"p{i}", requirement_code=f"REG-{i:03d}", title="t", exact_text="x", category="safety",  # noqa: E731
                                              mandatory=True, requirement_type="numeric_threshold", parameter_key="max_bench_height",
                                              comparator="lte", unit="m", document_id="d", document_title="D", **kw)
        cands = [
            ProvisionCandidate(mk(1, threshold_value=6), "approved", "active", False),
            ProvisionCandidate(mk(2, threshold_value=5), "approved", "active", False),
            ProvisionCandidate(mk(3, threshold_value=4), "pending", "active", False),
            ProvisionCandidate(mk(4, threshold_value=3, effective_date=date(2099, 1, 1)), "approved", "active", False),
            ProvisionCandidate(mk(5, threshold_value=7), "approved", "active", True),
        ]
        ctx = agent.build_context("kb", cands, date(2026, 12, 1))
        assert [p.id for p in ctx.provisions] == ["p1", "p2"]
        assert {e.provision_id for e in ctx.excluded} == {"p3", "p4", "p5"}
        assert len(ctx.conflicts) == 1 and ctx.conflicts[0].governing_provision_id == "p2"


# ---------------------------------------------------------------- document analysis
class TestDocumentAnalysis:
    def test_profile_extraction_and_normalisation(self, tmp_path):
        pages = pages_of(make_pdf(plan_pages("A", bench=5, water=250, green=10, capex_cr=8, opex_cr=0.4)), tmp_path)
        prof = DocumentAnalysisAgent(FixtureLLMProvider()).analyze(PlanDocumentContext("A", "Plan A", "a.pdf", pages), PREFS)
        assert prof.fields["max_bench_height"].normalized_value == 5
        assert prof.fields["capex"].normalized_value == 8e7 and prof.fields["capex"].normalized_unit == "INR"
        assert prof.fields["environmental_management_plan"].value_bool is True
        assert prof.fields["forest_land_area"].status == FieldStatus.missing  # not in the plan -> never fabricated

    def test_empty_document_raises(self):
        with pytest.raises(ValueError):
            DocumentAnalysisAgent(FixtureLLMProvider()).analyze(PlanDocumentContext("A", "A", "a.pdf", {1: "  "}), PREFS)

    def test_unverifiable_supporting_text(self, tmp_path):
        from app.agents.schemas.plan import RawExtractedField

        f = DocumentAnalysisAgent._normalize(RawExtractedField(parameter_key="lease_area", found=True, value_number=99, unit="ha", page=1,
                                                               supporting_text="Lease area is ninety nine hectares", confidence=0.9),
                                             "lease_area", {1: "Lease area: 20 hectares"}, PREFS)
        assert f.status == FieldStatus.unverified


# ---------------------------------------------------------------- compliance scrutiny
@pytest.fixture
def scenario(tmp_path):
    llm = FixtureLLMProvider()
    reg_pages = pages_of(regulation_pdf(), tmp_path)
    out = RegulatoryResearchAgent(llm).extract_provisions(RegulatoryDocumentContext("Synthetic", "", "", None, "reg.pdf"), reg_pages)
    ctx = RegulatoryResearchAgent(llm).build_context("kb", [ProvisionCandidate(r, "approved", "active", False) for r in to_records(out.accepted)],
                                                    date(2026, 12, 1))

    def plan(name, **kw):
        pages = pages_of(make_pdf(plan_pages(name, **kw)), tmp_path)
        prof = DocumentAnalysisAgent(llm).analyze(PlanDocumentContext(name, f"Plan {name}", f"{name}.pdf", pages), PREFS)
        retrieve = lambda q, k: [Excerpt(page=p, text=t) for p, t in pages.items()]  # noqa: E731
        return prof, pages, retrieve

    return llm, ctx, plan


class TestComplianceScrutiny:
    def test_pass_fail_and_qualitative(self, scenario):
        llm, ctx, plan = scenario
        agent = ComplianceScrutinyAgent(llm)
        prof, pages, retr = plan("B", bench=8, water=200, green=8, capex_cr=6, opex_cr=0.3)
        rep = agent.evaluate_plan(ctx, prof, pages, retr, PREFS)
        by_title = {next(p.title for p in ctx.provisions if p.id == r.provision_id): r for r in rep.results}
        assert by_title["Maximum bench height"].status == ComplianceStatus.FAIL
        assert by_title["Water consumption limit"].status == ComplianceStatus.PASS
        ob = by_title["Overburden disposal arrangements"]
        assert ob.status == ComplianceStatus.PASS and ob.method == "llm" and ob.evidence[0].verified
        assert rep.overall_status == "NON_COMPLIANT"

    def test_fabricated_quotes_are_downgraded(self, scenario):
        llm, ctx, plan = scenario
        llm.fabricate_quotes = True
        prof, pages, retr = plan("A", bench=5, water=250, green=10, capex_cr=8, opex_cr=0.4)
        rep = ComplianceScrutinyAgent(llm).evaluate_plan(ctx, prof, pages, retr, PREFS)
        qual = [r for r in rep.results if r.method == "llm"]
        assert qual and all(r.status == ComplianceStatus.INSUFFICIENT_INFORMATION and r.needs_review for r in qual)

    def test_missing_judgements_are_insufficient(self, scenario):
        llm, ctx, plan = scenario
        llm.drop_judgements = True
        prof, pages, retr = plan("A", bench=5, water=250, green=10, capex_cr=8, opex_cr=0.4)
        rep = ComplianceScrutinyAgent(llm).evaluate_plan(ctx, prof, pages, retr, PREFS)
        assert all(r.status == ComplianceStatus.INSUFFICIENT_INFORMATION for r in rep.results if r.method == "llm")

    def test_llm_failure_is_insufficient_not_pass(self, scenario):
        llm, ctx, plan = scenario
        prof, pages, retr = plan("A", bench=5, water=250, green=10, capex_cr=8, opex_cr=0.4)
        llm.fail_on = lambda schema, prompt: LLMError("boom") if schema == "QualitativeBatch" else None
        warnings: list[str] = []
        rep = ComplianceScrutinyAgent(llm).evaluate_plan(ctx, prof, pages, retr, PREFS, warnings)
        assert warnings and all(r.status == ComplianceStatus.INSUFFICIENT_INFORMATION for r in rep.results if r.method == "llm")
        assert apply_compliance_gate(["A"], {"A": rep}).eligible_plan_ids == []

    def test_prompt_injection_text_has_no_effect(self, scenario):
        llm, ctx, plan = scenario
        prof, pages, retr = plan("I", bench=9, water=250, green=10, capex_cr=8, opex_cr=0.4, injection=True)
        rep = ComplianceScrutinyAgent(llm).evaluate_plan(ctx, prof, pages, retr, PREFS)
        assert rep.overall_status == "NON_COMPLIANT"  # deterministic bench check still fails

    def test_orchestrator_fills_missing_results(self, scenario):
        llm, ctx, plan = scenario
        fixed, issues = Orchestrator.validate_compliance(["X"], ctx, {}, {"X": "extraction failed"})
        assert len(fixed["X"].results) == len(ctx.provisions)
        assert all(r.status == ComplianceStatus.INSUFFICIENT_INFORMATION for r in fixed["X"].results)


# ---------------------------------------------------------------- decision
class TestDecision:
    def test_template_fallback_on_llm_failure(self, scenario):
        from app.agents.schemas.compliance import GateResult

        llm, ctx, _ = scenario
        llm.fail_on = lambda schema, prompt: LLMError("narrative down") if schema == "RecommendationNarrative" else None
        warnings: list[str] = []
        rec = DecisionRecommendationAgent(llm).decide({"A": "Plan A"}, GateResult(eligible_plan_ids=[], ineligible={"A": ["REG-001: x"]}),
                                                      {}, None, ctx, warnings)
        assert rec.outcome == "NO_ELIGIBLE_PLAN" and rec.narrative_source == "template"
        assert "NO ELIGIBLE PLAN" in rec.narrative and warnings


def test_retry_on_transient_errors():
    attempts = {"n": 0}

    def flaky():
        attempts["n"] += 1
        if attempts["n"] < 2:
            raise LLMTransientError("429")
        return "ok"

    assert call_with_retry(flaky, attempts=3, base_delay=0) == "ok"
    with pytest.raises(LLMTransientError):
        call_with_retry(lambda: (_ for _ in ()).throw(LLMTransientError("503")), attempts=2, base_delay=0)


def test_regulation_fixture_is_synthetic():
    assert "NOT A REAL GOVERNMENT REGULATION" in REGULATION_PAGES[0][0]
