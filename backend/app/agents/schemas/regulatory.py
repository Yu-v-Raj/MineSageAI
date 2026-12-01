from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel, Field

Comparator = Literal["lte", "lt", "gte", "gt", "eq", "between", "is_true"]
RequirementType = Literal["numeric_threshold", "boolean_requirement", "completeness_check", "qualitative"]
Category = Literal["safety", "environment", "land_use", "water", "operations", "equipment", "reclamation", "financial", "other"]


class ApplicabilityCondition(BaseModel):
    """Structured condition under which a provision applies, e.g. lease_area gt 5 ha."""

    parameter_key: str
    comparator: Comparator
    value: float | bool
    unit: str | None = None


class ExtractedProvision(BaseModel):
    """What the Regulatory Research Agent's LLM returns for one provision (ingestion mode)."""

    title: str = Field(description="Short title for the provision")
    exact_text: str = Field(description="Verbatim wording copied from the document; no paraphrase")
    section: str | None = Field(default=None, description="Section/rule/clause reference as printed")
    page: int = Field(description="1-based page number where the exact_text appears")
    category: Category = "other"
    mandatory: bool = Field(description="True if the provision uses obligatory language (shall/must/required)")
    requirement_type: RequirementType
    parameter_key: str | None = Field(default=None, description="Key from the parameter catalogue, if the requirement constrains a catalogued quantity")
    comparator: Comparator | None = None
    threshold_value: float | None = None
    threshold_value_max: float | None = None
    unit: str | None = None
    required_parameters: list[list[str]] | None = Field(
        default=None,
        description="completeness_check only: groups of catalogue keys the plan must state; each inner list is satisfied "
                    "if ANY of its keys is stated, e.g. [[\"annual_production_capacity\"], [\"total_project_cost\", \"capex\"]]")
    applicability_text: str | None = Field(default=None, description="Verbatim applicability wording, if any")
    applicability_condition: ApplicabilityCondition | None = None
    interpretation_notes: str | None = Field(default=None, description="Your notes on interpretation; never treated as law")
    confidence: float = Field(ge=0, le=1)
    ambiguous: bool = Field(default=False, description="True if the wording is unclear, conditional or cross-references other text")


class ProvisionExtractionBatch(BaseModel):
    provisions: list[ExtractedProvision]


class ProvisionRecord(BaseModel):
    """An approved provision as used during evaluation."""

    id: str
    requirement_code: str
    title: str
    exact_text: str
    category: str
    mandatory: bool
    requirement_type: RequirementType
    parameter_key: str | None = None
    comparator: Comparator | None = None
    threshold_value: float | None = None
    threshold_value_max: float | None = None
    unit: str | None = None
    required_parameters: list[list[str]] | None = None
    applicability_text: str | None = None
    applicability_condition: ApplicabilityCondition | None = None
    document_id: str
    document_title: str
    section_ref: str | None = None
    page_number: int | None = None
    effective_date: date | None = None
    version: int = 1


class ProvisionConflict(BaseModel):
    parameter_key: str
    provision_ids: list[str]
    requirement_codes: list[str]
    description: str
    governing_provision_id: str


class ExcludedProvision(BaseModel):
    provision_id: str
    requirement_code: str
    reason: str


class RegulatoryContext(BaseModel):
    knowledge_base_id: str
    evaluation_date: date
    provisions: list[ProvisionRecord]
    conflicts: list[ProvisionConflict] = []
    excluded: list[ExcludedProvision] = []
