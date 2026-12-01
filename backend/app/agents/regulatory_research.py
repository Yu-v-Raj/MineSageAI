"""Agent 2 — Regulatory Research.

Ingestion mode: turn regulatory document pages into structured provisions (pending human review).
Evaluation mode: assemble the approved, active, effective provisions for a knowledge base and detect conflicts.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

from app.agents.prompts import REGULATORY_RESEARCH_SYSTEM
from app.agents.schemas.regulatory import (
    ExcludedProvision,
    ExtractedProvision,
    ProvisionExtractionBatch,
    ProvisionRecord,
    RegulatoryContext,
)
from app.core.logging import get_logger
from app.engines import units
from app.engines.conflicts import detect_conflicts
from app.engines.evidence import find_page_for_quote, normalize_text, verify_quote
from app.engines.parameters import catalogue_for_prompt, get_parameter
from app.llm.base import LLMProvider, wrap_document

log = get_logger(__name__)
PAGES_PER_WINDOW = 6
MAX_WINDOW_CHARS = 60_000


@dataclass
class RegulatoryDocumentContext:
    title: str
    authority: str
    version_label: str
    effective_date: date | None
    file_name: str


@dataclass
class ProvisionExtractionOutcome:
    accepted: list[ExtractedProvision] = field(default_factory=list)
    rejected: list[dict] = field(default_factory=list)
    windows: int = 0


@dataclass
class ProvisionCandidate:
    """A provision row as loaded from the DB for evaluation-mode filtering."""

    record: ProvisionRecord
    review_status: str
    status: str
    superseded: bool


class RegulatoryResearchAgent:
    name = "regulatory_research"

    def __init__(self, llm: LLMProvider):
        self.llm = llm

    # ------------------------------------------------------------------ ingestion
    def _windows(self, pages: dict[int, str]) -> list[list[int]]:
        windows: list[list[int]] = []
        current: list[int] = []
        size = 0
        for p in sorted(pages):
            n = len(pages[p])
            if current and (len(current) >= PAGES_PER_WINDOW or size + n > MAX_WINDOW_CHARS):
                windows.append(current)
                current, size = [], 0
            current.append(p)
            size += n
        if current:
            windows.append(current)
        return windows

    def extract_provisions(self, ctx: RegulatoryDocumentContext, pages: dict[int, str]) -> ProvisionExtractionOutcome:
        outcome = ProvisionExtractionOutcome()
        system = REGULATORY_RESEARCH_SYSTEM.replace("{catalogue}", catalogue_for_prompt())
        seen: set[str] = set()
        for window in self._windows({p: t for p, t in pages.items() if t.strip()}):
            outcome.windows += 1
            docs = "\n\n".join(wrap_document(ctx.file_name, pages[p], page=p) for p in window)
            prompt = (
                f"Document: {ctx.title}\nAuthority: {ctx.authority or 'not stated'}\nVersion: {ctx.version_label or 'not stated'}\n"
                f"Effective date: {ctx.effective_date or 'not stated'}\nPages in this window: {window}\n\n{docs}\n\n"
                "Extract the provisions from these pages."
            )
            batch = self.llm.generate_structured(system=system, prompt=prompt, schema=ProvisionExtractionBatch)
            for prov in batch.provisions:
                ok, reason = self._validate(prov, pages)
                key = normalize_text(prov.exact_text)
                if ok and key in seen:
                    ok, reason = False, "duplicate of an earlier extracted provision"
                if ok:
                    seen.add(key)
                    outcome.accepted.append(prov)
                else:
                    outcome.rejected.append({"title": prov.title, "page": prov.page, "reason": reason})
        return outcome

    def _validate(self, prov: ExtractedProvision, pages: dict[int, str]) -> tuple[bool, str]:
        """Deterministic post-processing: verify verbatim text and sanitise the structured mapping."""
        if not verify_quote(prov.exact_text, pages.get(prov.page, "")):
            found = find_page_for_quote(prov.exact_text, pages)
            if found is None:
                return False, "exact_text not found verbatim in the document (possible paraphrase or hallucination)"
            prov.page = found
        notes: list[str] = [prov.interpretation_notes] if prov.interpretation_notes else []
        if prov.requirement_type == "completeness_check":
            groups = [[k for k in g if get_parameter(k)] for g in (prov.required_parameters or [])]
            dropped = sorted({k for g in (prov.required_parameters or []) for k in g if not get_parameter(k)})
            groups = [g for g in groups if g]
            if dropped:
                notes.append(f"Unknown parameters dropped from completeness check: {', '.join(dropped)}.")
                prov.ambiguous = True
            if groups:
                prov.required_parameters = groups
                prov.parameter_key, prov.comparator, prov.threshold_value, prov.threshold_value_max = None, None, None, None
            else:
                notes.append("Converted to qualitative: completeness check without any catalogue parameters.")
                prov.requirement_type, prov.required_parameters, prov.ambiguous = "qualitative", None, True
        else:
            prov.required_parameters = None
        param = get_parameter(prov.parameter_key)
        if prov.requirement_type not in ("qualitative", "completeness_check"):
            problem = None
            if param is None:
                problem = f"parameter {prov.parameter_key!r} is not in the catalogue"
            elif prov.requirement_type == "numeric_threshold":
                if prov.comparator in (None, "is_true") or prov.threshold_value is None:
                    problem = "numeric requirement without a usable comparator/threshold"
                elif prov.comparator == "between" and prov.threshold_value_max is None:
                    problem = "range requirement without an upper bound"
                elif param.value_type != "number":
                    problem = f"parameter {param.key} is not numeric"
                else:
                    try:
                        if param.dimension == "currency":
                            units.parse_currency_unit(prov.unit or "")
                        elif prov.unit or param.dimension not in ("percent", "count"):
                            units.to_canonical(1.0, prov.unit or "", param.dimension)
                    except units.UnitError as exc:
                        problem = f"unit cannot be normalised ({exc})"
            elif prov.requirement_type == "boolean_requirement":
                if param.value_type != "boolean":
                    problem = f"parameter {param.key} is not boolean"
                prov.comparator = "is_true"
            if problem:
                notes.append(f"Converted to qualitative: {problem}.")
                prov.requirement_type = "qualitative"
                prov.parameter_key = None
                prov.comparator = None
                prov.threshold_value = None
                prov.threshold_value_max = None
                prov.ambiguous = True
        if prov.applicability_condition is not None and get_parameter(prov.applicability_condition.parameter_key) is None:
            notes.append("Structured applicability condition dropped (unknown parameter); wording kept.")
            prov.applicability_condition = None
            prov.ambiguous = True
        if prov.confidence < 0.6:
            prov.ambiguous = True
        prov.interpretation_notes = " ".join(n for n in notes if n) or None
        return True, ""

    # ------------------------------------------------------------------ evaluation
    def build_context(self, knowledge_base_id: str, candidates: list[ProvisionCandidate], evaluation_date: date) -> RegulatoryContext:
        provisions: list[ProvisionRecord] = []
        excluded: list[ExcludedProvision] = []
        for c in candidates:
            r = c.record
            reason = None
            if c.review_status != "approved":
                reason = f"not approved (review status: {c.review_status})"
            elif c.status != "active" or c.superseded:
                reason = f"not in force (status: {'superseded' if c.superseded else c.status})"
            elif r.effective_date and r.effective_date > evaluation_date:
                reason = f"not yet effective (effective {r.effective_date.isoformat()})"
            if reason:
                excluded.append(ExcludedProvision(provision_id=r.id, requirement_code=r.requirement_code, reason=reason))
            else:
                provisions.append(r)
        return RegulatoryContext(
            knowledge_base_id=knowledge_base_id,
            evaluation_date=evaluation_date,
            provisions=sorted(provisions, key=lambda p: p.requirement_code),
            conflicts=detect_conflicts(provisions),
            excluded=excluded,
        )
