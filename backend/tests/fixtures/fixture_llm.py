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

# ---- synthetic criteria (TEST-R rules): keyword in requirement text -> structured mapping ----------
RULE_SPECS: list[tuple[str, dict]] = [
    ("safety management programme", dict(title="Safety management programme (PPE and inspections)", category="safety",
                                         requirement_type="qualitative")),
    ("dust and sediment", dict(title="Dust and sediment/environmental management", category="environment",
                               requirement_type="qualitative")),
    ("water requirement must not exceed", dict(title="Daily water requirement limit", category="water",
                                               requirement_type="numeric_threshold", parameter_key="water_consumption",
                                               comparator="lte", unit="kL/day")),
    ("closure or reclamation", dict(title="Mine closure or reclamation approach", category="reclamation",
                                    requirement_type="qualitative")),
    ("must state annual production capacity and a cost estimate", dict(
        title="Production capacity and cost estimate stated", category="financial", requirement_type="completeness_check",
        required_parameters=[["annual_production_capacity"], ["total_project_cost", "capex", "opex_annual"]])),
]
RULE_ID_RE = re.compile(r"^(TEST-R\d+)$")

# Qualitative rules: which concepts the plan text must mention (all groups; any word within a group).
QUALITATIVE_EVIDENCE: dict[str, list[list[str]]] = {
    "safety management programme": [["ppe"], ["inspection"]],
    "dust and sediment": [["dust"]],
    "closure or reclamation": [["closure", "reclaim", "reclamation"]],
}

# ---- synthetic plan line formats: parameter -> regex over "Label: value unit" lines -------------
PLAN_PATTERNS: dict[str, str] = {
    "location": r"Location:\s*(?P<text>.+)",
    "lease_area": r"Lease area:\s*(?P<num>[\d.,]+)\s*(?P<unit>hectares|ha)",
    "mining_method": r"Mining method:\s*(?P<text>.+)",
    "annual_production_capacity": r"Annual production capacity:\s*(?P<num>[\d.,]+)\s*(?P<unit>tonnes per annum|tpa|MTPA)",
    "mine_life": r"Mine life:\s*(?P<num>[\d.]+)\s*(?P<unit>years)",
    "water_consumption": r"Daily water requirement:\s*(?P<num>[\d.,]+)\s*(?P<unit>kL/day|KLD|m3/day)",
    "workforce_total": r"Total workforce:\s*(?P<num>\d+)\s*(?P<unit>persons)",
    "capex": r"Capital expenditure:\s*(?:INR|₹)\s*(?P<num>[\d.,]+)\s*(?P<unit>crore|lakh)",
    "opex_annual": r"Annual operating expenditure:\s*(?:INR|₹)\s*(?P<num>[\d.,]+)\s*(?P<unit>crore|lakh)",
    "total_project_cost": r"Estimated total project cost:\s*(?:INR|₹)\s*(?P<num>[\d.,]+)\s*(?P<unit>crore|lakh)",
}
MONEY_KEYS = ("capex", "opex_annual", "total_project_cost")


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
        """Reads the criteria-sheet layout: a line 'TEST-Rnn', the requirement text, then 'Mandatory; <type>'."""
        provisions = []
        for page, text in DOC_RE.findall(prompt):
            lines = [ln.strip() for ln in text.splitlines()]
            for i, line in enumerate(lines):
                m = RULE_ID_RE.match(line)
                if m:
                    body: list[str] = []
                    kind = None
                    for nxt in lines[i + 1 : i + 6]:
                        if RULE_ID_RE.match(nxt):
                            break
                        if nxt.startswith(("Mandatory;", "Advisory;")):
                            kind = nxt
                            break
                        body.append(nxt)
                    if not kind or not body:
                        continue  # e.g. column headers of the expected-outcomes table
                    exact = " ".join(body)
                    spec = next((sp for frag, sp in RULE_SPECS if frag in exact), None) or dict(
                        title=exact[:60], category="other", requirement_type="qualitative")
                    threshold = None
                    if spec["requirement_type"] == "numeric_threshold":
                        num = re.search(r"(\d+(?:\.\d+)?)\s*kL/day", exact)
                        threshold = float(num.group(1)) if num else None
                    provisions.append(ExtractedProvision(exact_text=exact, page=int(page), section=m.group(1),
                                                         mandatory=kind.startswith("Mandatory"), threshold_value=threshold,
                                                         confidence=0.95, **spec))
                if "HALLUCINATE" in line:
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
                        f.unit = ("INR " + g["unit"]) if key in MONEY_KEYS else g["unit"]
                    elif "bool" in g and g["bool"]:
                        f.value_bool = g["bool"] == "Included"
                    elif "text" in g:
                        f.value_text = g["text"].strip()
                    found[key] = f
        for key in CATALOGUE:
            fields.append(found.get(key, RawExtractedField(parameter_key=key, found=False)))
        return PlanExtraction(fields=fields, summary="Synthetic mining plan used for automated testing.")

    def _qualitative(self, prompt: str) -> QualitativeBatch:
        reqs = re.findall(r'provision_id: (\S+)\n\s+code: \S+\n\s+title: .+\n\s+text: "(.+)"', prompt)
        excerpts = [(int(p) if p else None, t) for p, t in DOC_RE.findall(prompt)]
        # Split on sentence ends and on new "Label:" lines; re-join wrapped lines inside a sentence.
        sentences = [(page, " ".join(part.split())) for page, text in excerpts
                     for part in re.split(r"(?<=[.])\s+|\n(?=[A-Z][A-Za-z /-]*:)", text) if part.strip()]
        judgements = []
        for pid, text in reqs:
            if self.drop_judgements:
                continue
            if self.fabricate_quotes:
                judgements.append(QualitativeJudgement(provision_id=pid, status="PASS", reasoning="Fabricated.", confidence=0.95,
                                                       evidence=[QuoteRef(page=1, quote="The plan guarantees perfect compliance with every rule.")]))
                continue
            groups = next((g for frag, g in QUALITATIVE_EVIDENCE.items() if frag in text), None)
            quotes: list[QuoteRef] = []
            if groups:
                for group in groups:
                    hit = next(((pg, s) for pg, s in sentences if any(w in s.lower() for w in group)), None)
                    if hit is None:
                        quotes = []
                        break
                    if all(q.quote != hit[1] for q in quotes):
                        quotes.append(QuoteRef(page=hit[0], quote=hit[1]))
            if quotes:
                judgements.append(QualitativeJudgement(provision_id=pid, status="PASS", confidence=0.9, evidence=quotes,
                                                       reasoning="The plan excerpts describe the required arrangements."))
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
