from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, Field


class FieldStatus(str, Enum):
    extracted = "extracted"
    missing = "missing"
    unverified = "unverified"
    needs_clarification = "needs_clarification"


class RawExtractedField(BaseModel):
    """What the Document Analysis LLM returns for one parameter."""

    parameter_key: str
    found: bool = Field(description="False if the document does not state this value")
    value_number: float | None = None
    value_text: str | None = None
    value_bool: bool | None = None
    unit: str | None = Field(default=None, description="Unit exactly as written, e.g. 'ha', 'KLD', 'INR crore'")
    page: int | None = Field(default=None, description="1-based page where the value is stated")
    supporting_text: str | None = Field(default=None, description="Verbatim sentence from the document containing the value")
    confidence: float = Field(default=0.0, ge=0, le=1)


class PlanExtraction(BaseModel):
    fields: list[RawExtractedField]
    summary: str = Field(default="", description="2-3 sentence neutral summary of the plan")


class ExtractedField(BaseModel):
    parameter_key: str
    value_number: float | None = None
    value_text: str | None = None
    value_bool: bool | None = None
    unit: str | None = None
    normalized_value: float | None = None
    normalized_unit: str | None = None
    page: int | None = None
    supporting_text: str | None = None
    confidence: float = 0.0
    status: FieldStatus = FieldStatus.missing
    note: str | None = None

    @property
    def usable(self) -> bool:
        return self.status == FieldStatus.extracted


class PlanProfile(BaseModel):
    plan_id: str
    plan_name: str
    document_name: str
    fields: dict[str, ExtractedField]
    summary: str = ""
    warnings: list[str] = []

    def field(self, key: str) -> ExtractedField | None:
        return self.fields.get(key)
