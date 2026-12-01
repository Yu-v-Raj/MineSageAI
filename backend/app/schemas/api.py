"""Request/response models for the REST API."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, EmailStr, Field

from app.agents.schemas.preferences import EvaluationPreferences
from app.agents.schemas.regulatory import ApplicabilityCondition, Category, Comparator, RequirementType


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# --- auth ---------------------------------------------------------------------------------------
class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=10)
    full_name: str = Field(default="", max_length=255)


class UserOut(ORM):
    id: uuid.UUID
    email: str
    full_name: str
    role: str
    is_active: bool


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut


class CreateUserRequest(RegisterRequest):
    role: str = "analyst"


# --- projects -----------------------------------------------------------------------------------
class ProjectCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=5000)


class ProjectOut(ORM):
    id: uuid.UUID
    name: str
    description: str
    owner_id: uuid.UUID
    created_at: datetime
    updated_at: datetime
    plan_count: int = 0
    evaluation_count: int = 0


# --- documents ----------------------------------------------------------------------------------
class MiningPlanOut(ORM):
    id: uuid.UUID
    project_id: uuid.UUID
    name: str
    file_name: str
    mime_type: str
    file_size: int
    page_count: int | None
    processing_status: str
    processing_error: str | None
    created_at: datetime


class PageOut(BaseModel):
    page_number: int
    text: str
    ocr: bool


# --- regulations --------------------------------------------------------------------------------
class KnowledgeBaseCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: str = ""
    jurisdiction: str = ""
    is_test: bool = False


class KnowledgeBaseOut(ORM):
    id: uuid.UUID
    name: str
    description: str
    jurisdiction: str
    is_test: bool
    created_at: datetime
    document_count: int = 0
    approved_provisions: int = 0
    pending_provisions: int = 0


class RegulatoryDocumentOut(ORM):
    id: uuid.UUID
    knowledge_base_id: uuid.UUID
    title: str
    authority: str
    document_type: str
    version_label: str
    effective_date: date | None
    supersedes_document_id: uuid.UUID | None
    status: str
    file_name: str
    file_size: int
    page_count: int | None
    processing_status: str
    processing_error: str | None
    extraction_status: str
    extraction_error: str | None
    created_at: datetime
    provision_counts: dict[str, int] = {}


class RegulatoryDocumentUpdate(BaseModel):
    title: str | None = None
    authority: str | None = None
    version_label: str | None = None
    effective_date: date | None = None
    status: str | None = Field(default=None, pattern="^(active|superseded|repealed)$")
    supersedes_document_id: uuid.UUID | None = None


class ProvisionOut(ORM):
    id: uuid.UUID
    document_id: uuid.UUID
    knowledge_base_id: uuid.UUID
    requirement_code: str
    title: str
    exact_text: str
    category: str
    mandatory: bool
    requirement_type: str
    parameter_key: str | None
    comparator: str | None
    threshold_value: float | None
    threshold_value_max: float | None
    unit: str | None
    required_parameters: list[list[str]] | None = None
    applicability_text: str | None
    applicability_condition: dict[str, Any] | None
    section_ref: str | None
    page_number: int | None
    effective_date: date | None
    status: str
    supersedes_provision_id: uuid.UUID | None
    version: int
    review_status: str
    ambiguous: bool
    extraction_confidence: float | None
    interpretation_notes: str | None
    source: str
    reviewed_by: uuid.UUID | None
    reviewed_at: datetime | None
    review_notes: str | None
    updated_at: datetime
    document_title: str | None = None


class ProvisionWrite(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    exact_text: str = Field(min_length=1)
    category: Category = "other"
    mandatory: bool = True
    requirement_type: RequirementType = "qualitative"
    parameter_key: str | None = None
    comparator: Comparator | None = None
    threshold_value: float | None = None
    threshold_value_max: float | None = None
    unit: str | None = None
    required_parameters: list[list[str]] | None = None
    applicability_text: str | None = None
    applicability_condition: ApplicabilityCondition | None = None
    section_ref: str | None = None
    page_number: int | None = None
    effective_date: date | None = None
    status: str = Field(default="active", pattern="^(active|superseded|repealed)$")
    supersedes_provision_id: uuid.UUID | None = None
    interpretation_notes: str | None = None
    ambiguous: bool = False


class ProvisionCreate(ProvisionWrite):
    document_id: uuid.UUID


class ReviewDecision(BaseModel):
    notes: str = ""


# --- evaluations --------------------------------------------------------------------------------
class EvaluationCreate(BaseModel):
    project_id: uuid.UUID
    knowledge_base_id: uuid.UUID
    plan_ids: list[uuid.UUID] = Field(min_length=1, max_length=20)
    name: str = Field(default="", max_length=200)
    preferences: EvaluationPreferences = EvaluationPreferences()


class EvaluationOut(ORM):
    id: uuid.UUID
    project_id: uuid.UUID
    knowledge_base_id: uuid.UUID
    name: str
    status: str
    current_stage: str | None
    preferences: dict[str, Any]
    outcome: str | None
    error: str | None
    started_at: datetime | None
    completed_at: datetime | None
    created_at: datetime
    project_name: str | None = None
    knowledge_base_name: str | None = None
    knowledge_base_is_test: bool = False
    plans: list[dict[str, Any]] = []
    recommended_plan_name: str | None = None


class AgentExecutionOut(ORM):
    id: uuid.UUID
    agent_name: str
    plan_id: uuid.UUID | None
    task: str
    status: str
    attempt: int
    started_at: datetime | None
    completed_at: datetime | None
    duration_ms: int | None
    summary: str | None
    error: str | None
    output: dict[str, Any] | None = None


class WorkflowEventOut(ORM):
    seq: int
    agent_name: str | None
    event_type: str
    message: str
    payload: dict[str, Any] | None
    created_at: datetime
