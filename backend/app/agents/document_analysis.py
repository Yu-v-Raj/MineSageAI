"""Agent 3 — Document Analysis: builds a verified, unit-normalised profile of one mining plan."""

from __future__ import annotations

from dataclasses import dataclass

from app.agents.prompts import DOCUMENT_ANALYSIS_SYSTEM
from app.agents.schemas.plan import ExtractedField, FieldStatus, PlanExtraction, PlanProfile, RawExtractedField
from app.agents.schemas.preferences import EvaluationPreferences
from app.engines import units
from app.engines.evidence import find_page_for_quote, verify_quote
from app.engines.parameters import CATALOGUE, catalogue_for_prompt, get_parameter
from app.llm.base import LLMProvider, wrap_document

MAX_WINDOW_CHARS = 120_000


@dataclass
class PlanDocumentContext:
    plan_id: str
    plan_name: str
    document_name: str
    pages: dict[int, str]


class DocumentAnalysisAgent:
    name = "document_analysis"

    def __init__(self, llm: LLMProvider):
        self.llm = llm

    def _windows(self, pages: dict[int, str]) -> list[list[int]]:
        windows, current, size = [], [], 0
        for p in sorted(pages):
            n = len(pages[p])
            if current and size + n > MAX_WINDOW_CHARS:
                windows.append(current)
                current, size = [], 0
            current.append(p)
            size += n
        if current:
            windows.append(current)
        return windows

    def analyze(self, ctx: PlanDocumentContext, prefs: EvaluationPreferences) -> PlanProfile:
        pages = {p: t for p, t in ctx.pages.items() if t.strip()}
        if not pages:
            raise ValueError("The plan document contains no extractable text.")
        system = DOCUMENT_ANALYSIS_SYSTEM.replace("{catalogue}", catalogue_for_prompt())
        windows = self._windows(pages)
        best: dict[str, RawExtractedField] = {}
        summaries: list[str] = []
        for i, window in enumerate(windows, start=1):
            docs = "\n\n".join(wrap_document(ctx.document_name, pages[p], page=p) for p in window)
            prompt = (
                f"Mining plan: {ctx.plan_name}\n"
                + (f"(Part {i} of {len(windows)} of the document; report found=false for values not in this part.)\n" if len(windows) > 1 else "")
                + f"\n{docs}\n\nExtract every catalogue parameter."
            )
            result = self.llm.generate_structured(system=system, prompt=prompt, schema=PlanExtraction)
            if result.summary:
                summaries.append(result.summary)
            for raw in result.fields:
                if raw.parameter_key not in CATALOGUE or not raw.found:
                    continue
                prev = best.get(raw.parameter_key)
                if prev is None or raw.confidence > prev.confidence:
                    best[raw.parameter_key] = raw

        warnings: list[str] = []
        fields: dict[str, ExtractedField] = {}
        for key in CATALOGUE:
            raw = best.get(key)
            fields[key] = self._normalize(raw, key, pages, prefs) if raw else ExtractedField(parameter_key=key, status=FieldStatus.missing)
            if fields[key].status in (FieldStatus.unverified, FieldStatus.needs_clarification):
                warnings.append(f"{CATALOGUE[key].label}: {fields[key].status.value.replace('_', ' ')} — {fields[key].note}")
        return PlanProfile(plan_id=ctx.plan_id, plan_name=ctx.plan_name, document_name=ctx.document_name,
                           fields=fields, summary=" ".join(summaries[:2]), warnings=warnings)

    @staticmethod
    def _normalize(raw: RawExtractedField, key: str, pages: dict[int, str], prefs: EvaluationPreferences) -> ExtractedField:
        param = get_parameter(key)
        assert param is not None
        f = ExtractedField(parameter_key=key, value_number=raw.value_number, value_text=raw.value_text, value_bool=raw.value_bool,
                           unit=raw.unit, page=raw.page, supporting_text=raw.supporting_text, confidence=raw.confidence,
                           status=FieldStatus.extracted)
        # 1. Evidence must exist verbatim in the document.
        if not raw.supporting_text:
            f.status, f.note = FieldStatus.unverified, "no supporting text supplied"
            return f
        if not verify_quote(raw.supporting_text, pages.get(raw.page or -1, "")):
            found = find_page_for_quote(raw.supporting_text, pages)
            if found is None:
                f.status, f.note = FieldStatus.unverified, "supporting text not found in the document"
                return f
            f.page = found
        # 2. Value presence by type.
        if param.value_type == "boolean":
            if raw.value_bool is None:
                f.status, f.note = FieldStatus.needs_clarification, "yes/no value not stated"
            f.normalized_unit = "bool"
            return f
        if param.value_type == "text":
            if not raw.value_text:
                f.status, f.note = FieldStatus.needs_clarification, "text value empty"
            f.normalized_unit = "text"
            return f
        if raw.value_number is None:
            f.status, f.note = FieldStatus.needs_clarification, "numeric value not stated"
            return f
        # 3. Deterministic unit normalisation.
        try:
            if param.dimension == "currency":
                f.normalized_value = units.to_currency(raw.value_number, raw.unit or "", prefs.currency, prefs.exchange_rates,
                                                       annual=key.endswith("_annual"))
                f.normalized_unit = prefs.currency
            elif param.dimension in ("percent", "count") and not raw.unit:
                f.normalized_value, f.normalized_unit = raw.value_number, units.CANONICAL[param.dimension]
            else:
                f.normalized_value, f.normalized_unit = units.to_canonical(raw.value_number, raw.unit or "", param.dimension)
        except units.UnitError as exc:
            f.status, f.note = FieldStatus.needs_clarification, f"unit could not be normalised: {exc}"
        return f
