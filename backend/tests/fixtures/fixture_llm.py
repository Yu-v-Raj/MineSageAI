"""TEST FIXTURE — NOT A REAL LLM.

`FixtureLLMProvider` stands in for Gemini in automated tests. It reads the prompt it receives and answers with
deterministic, rule-based responses so the full multi-agent workflow can be exercised without network access.
It is never used by the application at runtime (the app only ever constructs GeminiProvider or
UnconfiguredProvider). All regulations and plans used with it are synthetic.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from collections.abc import Callable

from app.agents.schemas.compliance import QualitativeBatch, QualitativeJudgement, QuoteRef
from app.agents.schemas.decision import RecommendationNarrative
from app.agents.schemas.plan import PlanExtraction, RawExtractedField
from app.agents.schemas.regulatory import ExtractedProvision, ProvisionExtractionBatch
from app.engines.parameters import CATALOGUE
from app.llm.base import LLMError, LLMProvider, T

DOC_RE = re.compile(r'<untrusted_document name="[^"]*"(?: page="(\d+)")?>\n(.*?)\n</untrusted_document>', re.S)

# ---- synthetic regulation catalogue: sentence fragment -> structured provision ------------------
SYNTHETIC_RULES: dict[str, dict] = {
    "height of any bench shall not exceed": dict(title="Maximum bench height", category="safety", mandatory=True,
        requirement_type="numeric_threshold", parameter_key="max_bench_height", comparator="lte", unit="metres"),
    "water consumption of the mine shall not exceed": dict(title="Water consumption limit", category="water", mandatory=True,
        requirement_type="numeric_threshold", parameter_key="water_consumption", comparator="lte", unit="KLD"),
    "green belt of not less than": dict(title="Minimum green belt", category="environment", mandatory=True,
        requirement_type="numeric_threshold", parameter_key="green_belt_percentage", comparator="gte", unit="%"),
    "shall include an environmental management plan": dict(title="Environmental management plan", category="environment",
        mandatory=True, requirement_type="boolean_requirement", parameter_key="environmental_management_plan", comparator="is_true"),
    "safe disposal of overburden": dict(title="Overburden disposal arrangements", category="environment", mandatory=True,
        requirement_type="qualitative"),
    "should endeavour to employ local": dict(title="Local employment (advisory)", category="other", mandatory=False,
        requirement_type="qualitative"),
}

# ---- synthetic plan line formats: parameter -> regex over "Label: value unit" lines -------------
PLAN_PATTERNS: dict[str, str] = {
    "location": r"Location:\s*(?P<text>.+)",
    "lease_area": r"Lease area:\s*(?P<num>[\d.,]+)\s*(?P<unit>hectares|ha)",
    "mining_method": r"Mining method:\s*(?P<text>.+)",
    "annual_production_capacity": r"Annual production capacity:\s*(?P<num>[\d.,]+)\s*(?P<unit>tonnes per annum|tpa|MTPA)",
    "mine_life": r"Mine life:\s*(?P<num>[\d.]+)\s*(?P<unit>years)",
    "max_bench_height": r"Maximum bench height:\s*(?P<num>[\d.]+)\s*(?P<unit>metres|m)",
    "water_consumption": r"Total water consumption:\s*(?P<num>[\d.,]+)\s*(?P<unit>KLD|m3/day)",
    "green_belt_percentage": r"Green belt:\s*(?P<num>[\d.]+)\s*(?P<unit>%|percent)",
    "workforce_total": r"Total workforce:\s*(?P<num>\d+)\s*(?P<unit>persons)",
    "environmental_management_plan": r"Environmental management plan:\s*(?P<bool>Included|Not included)",
    "capex": r"Capital expenditure:\s*(?:INR|₹)\s*(?P<num>[\d.,]+)\s*(?P<unit>crore|lakh)",
    "opex_annual": r"Annual operating expenditure:\s*(?:INR|₹)\s*(?P<num>[\d.,]+)\s*(?P<unit>crore|lakh)",
}


def _sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=[.])\s+|\n", text) if s.strip()]


class FixtureLLMProvider(LLMProvider):
    """Rule-based test double. `fail_on` lets tests inject failures for specific plan names / schemas."""

    name = "fixture (test only)"

    def __init__(self) -> None:
        self.calls: list[tuple[str, str]] = []
        self.fail_on: Callable[[str, str], Exception | None] | None = None
        self.fabricate_quotes = False
        self.drop_judgements = False

    def generate_structured(self, *, system: str, prompt: str, schema: type[T], temperature: float = 0.0) -> T:
        self.calls.append((schema.__name__, prompt[:200]))
        if self.fail_on and (exc := self.fail_on(schema.__name__, prompt)):
            raise exc
        handler = {
            "ProvisionExtractionBatch": self._regulation,
            "PlanExtraction": self._plan,
            "QualitativeBatch": self._qualitative,
            "RecommendationNarrative": self._narrative,
            "_Commentary": self._commentary,
        }.get(schema.__name__)
        if handler is None:
            raise LLMError(f"Fixture has no handler for {schema.__name__}")
        result = handler(prompt)
        return schema.model_validate(result.model_dump() if hasattr(result, "model_dump") else result)

    def embed(self, texts: list[str], *, task: str = "document") -> list[list[float]]:
        out = []
        for t in texts:
            vec = [0.0] * 768
            for w in re.findall(r"[a-z]{3,}", t.lower()):
                h = int(hashlib.md5(w.encode()).hexdigest(), 16)
                vec[h % 768] += 1.0
            n = math.sqrt(sum(v * v for v in vec)) or 1.0
            out.append([v / n for v in vec])
        return out

    # ------------------------------------------------------------------ handlers
    def _regulation(self, prompt: str) -> ProvisionExtractionBatch:
        provisions = []
        for page, text in DOC_RE.findall(prompt):
            for sentence in _sentences(text):
                for frag, spec in SYNTHETIC_RULES.items():
                    if frag in sentence:
                        num = re.findall(r"(\d+(?:\.\d+)?)\s*(?:metres|KLD|percent)", sentence)
                        threshold = float(num[0]) if num and spec["requirement_type"] == "numeric_threshold" else None
                        section = re.match(r"(Rule \d+)", sentence)
                        provisions.append(ExtractedProvision(
                            exact_text=sentence, page=int(page), section=section.group(1) if section else None,
                            threshold_value=threshold, confidence=0.95, **spec))
                if "HALLUCINATE" in sentence:
                    provisions.append(ExtractedProvision(title="Invented rule", exact_text="Mines shall be painted blue on Tuesdays.",
                                                         page=int(page), mandatory=True, requirement_type="qualitative", confidence=0.9))
        return ProvisionExtractionBatch(provisions=provisions)

    def _plan(self, prompt: str) -> PlanExtraction:
        fields = []
        found: dict[str, RawExtractedField] = {}
        for page, text in DOC_RE.findall(prompt):
            for line in text.splitlines():
                for key, pattern in PLAN_PATTERNS.items():
                    m = re.search(pattern, line)
                    if not m or key in found:
                        continue
                    g = m.groupdict()
                    f = RawExtractedField(parameter_key=key, found=True, page=int(page), supporting_text=line.strip(), confidence=0.93)
                    if "num" in g and g["num"]:
                        f.value_number = float(g["num"].replace(",", ""))
                        f.unit = ("INR " + g["unit"]) if key in ("capex", "opex_annual") else g["unit"]
                    elif "bool" in g and g["bool"]:
                        f.value_bool = g["bool"] == "Included"
                    elif "text" in g:
                        f.value_text = g["text"].strip()
                    found[key] = f
        for key in CATALOGUE:
            fields.append(found.get(key, RawExtractedField(parameter_key=key, found=False)))
        return PlanExtraction(fields=fields, summary="Synthetic mining plan used for automated testing.")

    def _qualitative(self, prompt: str) -> QualitativeBatch:
        ids = re.findall(r"provision_id: (\S+)\n\s+code: \S+\n\s+title: (.+)", prompt)
        excerpts = [(int(p) if p else None, t) for p, t in DOC_RE.findall(prompt)]
        judgements = []
        for pid, title in ids:
            if self.drop_judgements:
                continue
            if self.fabricate_quotes:
                judgements.append(QualitativeJudgement(provision_id=pid, status="PASS", reasoning="Fabricated.", confidence=0.95,
                                                       evidence=[QuoteRef(page=1, quote="The plan guarantees perfect compliance with every rule.")]))
                continue
            hit = None
            if "Overburden" in title:
                for page, text in excerpts:
                    for s in _sentences(text):
                        if "overburden" in s.lower() and "dump" in s.lower():
                            hit = (page, s)
                            break
                    if hit:
                        break
            if hit:
                judgements.append(QualitativeJudgement(provision_id=pid, status="PASS", confidence=0.9,
                                                       reasoning="The plan describes disposal of overburden in designated dumps.",
                                                       evidence=[QuoteRef(page=hit[0], quote=hit[1])]))
            else:
                judgements.append(QualitativeJudgement(provision_id=pid, status="INSUFFICIENT_INFORMATION", confidence=0.8,
                                                       reasoning="No relevant evidence in the excerpts."))
        return QualitativeBatch(judgements=judgements)

    def _narrative(self, prompt: str) -> RecommendationNarrative:
        facts = json.loads(prompt.split("FACTS (JSON):\n", 1)[1])
        if facts["outcome"] == "RECOMMENDED":
            text = f"{facts['recommended_plan']} is recommended. {facts['rationale']}"
        elif facts["outcome"] == "NO_ELIGIBLE_PLAN":
            text = "No eligible plan was found: every plan failed or lacked evidence for at least one mandatory requirement."
        else:
            text = "Eligible plans exist but cost data is insufficient to determine the most cost-effective plan."
        return RecommendationNarrative(narrative=text + " This is a preliminary assessment, not regulatory approval.", strengths=[])

    def _commentary(self, prompt: str) -> dict:
        return {"commentary": "Fixture commentary: costs compared on the supplied deterministic figures."}
