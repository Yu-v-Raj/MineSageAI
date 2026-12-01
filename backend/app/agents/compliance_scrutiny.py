"""Agent 4 — Compliance Scrutiny: evaluates every plan against every applicable provision with evidence."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from app.agents.prompts import COMPLIANCE_SCRUTINY_SYSTEM
from app.agents.schemas.compliance import (
    ComplianceResult,
    ComplianceStatus,
    EvidenceItem,
    PlanComplianceReport,
    QualitativeBatch,
)
from app.agents.schemas.plan import PlanProfile
from app.agents.schemas.preferences import EvaluationPreferences
from app.agents.schemas.regulatory import ProvisionRecord, RegulatoryContext
from app.core.logging import get_logger
from app.engines.compliance import evaluate_applicability, evaluate_completeness, evaluate_deterministic, summarize
from app.engines.evidence import find_page_for_quote, verify_quote
from app.engines.parameters import get_parameter
from app.llm.base import LLMError, LLMProvider, wrap_document
from app.llm.retry import call_with_retry

log = get_logger(__name__)
BATCH_SIZE = 8
EXCERPTS_PER_PROVISION = 4
REVIEW_CONFIDENCE = 0.7


@dataclass
class Excerpt:
    page: int | None
    text: str


Retriever = Callable[[str, int], list[Excerpt]]


class ComplianceScrutinyAgent:
    name = "compliance_scrutiny"

    def __init__(self, llm: LLMProvider):
        self.llm = llm

    @staticmethod
    def is_deterministic(p: ProvisionRecord) -> bool:
        if p.requirement_type == "completeness_check":
            return bool(p.required_parameters)
        param = get_parameter(p.parameter_key)
        return param is not None and p.requirement_type in ("numeric_threshold", "boolean_requirement")

    def evaluate_plan(
        self,
        context: RegulatoryContext,
        profile: PlanProfile,
        pages: dict[int, str],
        retrieve: Retriever,
        prefs: EvaluationPreferences,
        warnings: list[str] | None = None,
    ) -> PlanComplianceReport:
        warnings = warnings if warnings is not None else []
        results: list[ComplianceResult] = []
        qualitative: list[tuple[ProvisionRecord, bool, str]] = []  # (provision, applicability_unknown, note)
        conflict_ids = {pid for c in context.conflicts for pid in c.provision_ids}

        for prov in context.provisions:
            applies, note = evaluate_applicability(prov.applicability_condition, profile)
            if applies is False:
                results.append(ComplianceResult(
                    plan_id=profile.plan_id, provision_id=prov.id, requirement_code=prov.requirement_code,
                    status=ComplianceStatus.NOT_APPLICABLE, method="deterministic", mandatory=prov.mandatory,
                    reasoning=f"Not applicable: {note}", confidence=1.0,
                ))
                continue
            unknown = applies is None
            if self.is_deterministic(prov):
                r = (evaluate_completeness(prov, profile) if prov.requirement_type == "completeness_check"
                     else evaluate_deterministic(prov, profile, prefs.currency, prefs.exchange_rates))
                if unknown:
                    r.needs_review = True
                    r.reasoning += f" Applicability could not be confirmed ({note}); treated as applicable."
                results.append(r)
            else:
                qualitative.append((prov, unknown, note))

        for i in range(0, len(qualitative), BATCH_SIZE):
            results.extend(self._judge_batch(qualitative[i : i + BATCH_SIZE], profile, pages, retrieve, warnings))

        for r in results:
            if r.provision_id in conflict_ids:
                r.needs_review = True
                r.reasoning += " (This provision is part of a detected regulatory conflict; see review items.)"
        order = {p.id: n for n, p in enumerate(context.provisions)}
        results.sort(key=lambda r: order.get(r.provision_id, 0))
        return summarize(profile.plan_id, results)

    # ------------------------------------------------------------------ qualitative
    def _judge_batch(self, batch, profile: PlanProfile, pages: dict[int, str], retrieve: Retriever, warnings: list[str]) -> list[ComplianceResult]:
        excerpts: dict[tuple[int | None, str], Excerpt] = {}
        for prov, _, _ in batch:
            for ex in retrieve(f"{prov.title}. {prov.exact_text}", EXCERPTS_PER_PROVISION):
                excerpts.setdefault((ex.page, ex.text[:80]), ex)

        def base(prov: ProvisionRecord) -> dict:
            return dict(plan_id=profile.plan_id, provision_id=prov.id, requirement_code=prov.requirement_code,
                        method="llm", mandatory=prov.mandatory)

        if not excerpts:
            return [ComplianceResult(**base(p), status=ComplianceStatus.INSUFFICIENT_INFORMATION, needs_review=unknown,
                                     reasoning="No passage in the plan relates to this requirement.")
                    for p, unknown, _ in batch]

        reqs = "\n".join(
            f"- provision_id: {p.id}\n  code: {p.requirement_code}\n  title: {p.title}\n  text: \"{p.exact_text}\"\n"
            + (f"  applicability: \"{p.applicability_text}\"\n" if p.applicability_text else "")
            for p, _, _ in batch
        )
        docs = "\n\n".join(wrap_document(profile.document_name, ex.text, page=ex.page) for ex in excerpts.values())
        prompt = (f"Mining plan: {profile.plan_name}\n\nREQUIREMENTS (from approved government provisions):\n{reqs}\n"
                  f"PLAN EXCERPTS:\n{docs}\n\nReturn one judgement per provision_id.")
        try:
            out = call_with_retry(lambda: self.llm.generate_structured(system=COMPLIANCE_SCRUTINY_SYSTEM, prompt=prompt, schema=QualitativeBatch))
        except LLMError as exc:
            msg = f"Qualitative judgement failed for {profile.plan_name} ({', '.join(p.requirement_code for p, _, _ in batch)}): {exc}"
            warnings.append(msg)
            log.error(msg)
            return [ComplianceResult(**base(p), status=ComplianceStatus.INSUFFICIENT_INFORMATION, needs_review=True,
                                     reasoning=f"Automated judgement unavailable (LLM error); manual review required. {exc}")
                    for p, _, _ in batch]

        by_id = {j.provision_id: j for j in out.judgements}
        results = []
        for prov, unknown, note in batch:
            j = by_id.get(prov.id)
            if j is None:
                results.append(ComplianceResult(**base(prov), status=ComplianceStatus.INSUFFICIENT_INFORMATION, needs_review=True,
                                                reasoning="The agent returned no judgement for this requirement; manual review required."))
                continue
            evidence: list[EvidenceItem] = []
            for q in j.evidence:
                verified = verify_quote(q.quote, pages.get(q.page or -1, ""))
                page = q.page
                if not verified:
                    found = find_page_for_quote(q.quote, pages)
                    if found is not None:
                        verified, page = True, found
                evidence.append(EvidenceItem(document=profile.document_name, page=page, quote=q.quote, verified=verified))
            status = j.status
            reasoning = j.reasoning
            needs_review = j.confidence < REVIEW_CONFIDENCE or unknown
            if status != ComplianceStatus.INSUFFICIENT_INFORMATION and not any(e.verified for e in evidence):
                reasoning = (f"Agent proposed {status.value} but none of its quotes could be verified in the plan text; "
                             f"downgraded. Original reasoning: {reasoning}")
                status = ComplianceStatus.INSUFFICIENT_INFORMATION
                needs_review = True
            if status == ComplianceStatus.NOT_APPLICABLE and not prov.applicability_text:
                needs_review = True
                reasoning += " (NOT_APPLICABLE asserted for a provision without applicability wording; verify.)"
            if unknown:
                reasoning += f" Applicability could not be confirmed ({note}); treated as applicable."
            results.append(ComplianceResult(**base(prov), status=status, reasoning=reasoning, evidence=evidence,
                                            needs_review=needs_review, confidence=j.confidence))
        return results
