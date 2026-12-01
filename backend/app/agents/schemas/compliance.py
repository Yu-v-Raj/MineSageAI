from __future__ import annotations

from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, Field


class ComplianceStatus(str, Enum):
    PASS = "PASS"
    FAIL = "FAIL"
    INSUFFICIENT_INFORMATION = "INSUFFICIENT_INFORMATION"
    NOT_APPLICABLE = "NOT_APPLICABLE"


class EvidenceItem(BaseModel):
    document: str
    page: int | None = None
    quote: str
    verified: bool = False
    source: Literal["plan", "regulation"] = "plan"


class ComplianceResult(BaseModel):
    plan_id: str
    provision_id: str
    requirement_code: str
    status: ComplianceStatus
    method: Literal["deterministic", "llm", "orchestrator"]
    mandatory: bool
    reasoning: str
    extracted_value: dict[str, Any] | None = None
    threshold: dict[str, Any] | None = None
    evidence: list[EvidenceItem] = []
    needs_review: bool = False
    confidence: float | None = None


class PlanComplianceReport(BaseModel):
    plan_id: str
    results: list[ComplianceResult]
    overall_status: Literal["COMPLIANT", "NON_COMPLIANT", "INCOMPLETE"]
    counts: dict[str, int]
    mandatory_counts: dict[str, int]
    compliance_percentage: float | None = Field(default=None, description="Informational only — not proof of legal compliance")


class GateResult(BaseModel):
    eligible_plan_ids: list[str]
    ineligible: dict[str, list[str]]  # plan_id -> reasons


# --- LLM contract for qualitative judgements -------------------------------------------------
class QuoteRef(BaseModel):
    page: int | None = None
    quote: str = Field(description="Verbatim text copied from the mining plan excerpt")


class QualitativeJudgement(BaseModel):
    provision_id: str
    status: ComplianceStatus
    reasoning: str = Field(description="Concise reasoning that refers only to the quoted evidence")
    evidence: list[QuoteRef] = []
    confidence: float = Field(ge=0, le=1)


class QualitativeBatch(BaseModel):
    judgements: list[QualitativeJudgement]
