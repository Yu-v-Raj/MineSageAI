"""SQLAlchemy ORM models. See docs/DATABASE_SCHEMA.md for the rationale behind each table."""

from __future__ import annotations

import enum
import uuid
from datetime import date, datetime, timezone
from typing import Any

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    BigInteger,
    Boolean,
    Computed,
    Date,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Identity,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB, TSVECTOR, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

EMBEDDING_DIM = 768


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _enum(e: type[enum.Enum], name: str) -> Enum:
    return Enum(e, name=name, native_enum=False, length=40, values_callable=lambda x: [m.value for m in x])


class Base(DeclarativeBase):
    type_annotation_map = {dict[str, Any]: JSONB, list[Any]: JSONB}


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)


def uuid_pk() -> Mapped[uuid.UUID]:
    return mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)


# ---------------------------------------------------------------------------
# Enums
# ---------------------------------------------------------------------------
class UserRole(str, enum.Enum):
    admin = "admin"
    reviewer = "reviewer"
    analyst = "analyst"


class ProcessingStatus(str, enum.Enum):
    uploaded = "uploaded"
    processing = "processing"
    processed = "processed"
    failed = "failed"
    ocr_required = "ocr_required"


class ExtractionStatus(str, enum.Enum):
    pending = "pending"
    running = "running"
    completed = "completed"
    failed = "failed"
    skipped = "skipped"


class RegulatoryStatus(str, enum.Enum):
    active = "active"
    superseded = "superseded"
    repealed = "repealed"


class ReviewStatus(str, enum.Enum):
    pending = "pending"
    approved = "approved"
    rejected = "rejected"


class RunStatus(str, enum.Enum):
    queued = "queued"
    running = "running"
    completed = "completed"
    failed = "failed"
    cancelled = "cancelled"


class AgentStatus(str, enum.Enum):
    pending = "pending"
    running = "running"
    completed = "completed"
    failed = "failed"
    awaiting_review = "awaiting_review"
    skipped = "skipped"


# ---------------------------------------------------------------------------
# Identity
# ---------------------------------------------------------------------------
class User(TimestampMixin, Base):
    __tablename__ = "users"
    id: Mapped[uuid.UUID] = uuid_pk()
    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    full_name: Mapped[str] = mapped_column(String(255), default="", nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[UserRole] = mapped_column(_enum(UserRole, "user_role"), default=UserRole.analyst, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class AuditLog(Base):
    __tablename__ = "audit_logs"
    id: Mapped[uuid.UUID] = uuid_pk()
    actor_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    action: Mapped[str] = mapped_column(String(80), nullable=False)
    entity_type: Mapped[str] = mapped_column(String(60), nullable=False)
    entity_id: Mapped[str | None] = mapped_column(String(64))
    before: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    after: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    ip: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    __table_args__ = (Index("ix_audit_entity", "entity_type", "entity_id"), Index("ix_audit_created", "created_at"))


# ---------------------------------------------------------------------------
# Regulatory knowledge base (kept separate from project data)
# ---------------------------------------------------------------------------
class KnowledgeBase(TimestampMixin, Base):
    __tablename__ = "knowledge_bases"
    id: Mapped[uuid.UUID] = uuid_pk()
    name: Mapped[str] = mapped_column(String(200), unique=True, nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    jurisdiction: Mapped[str] = mapped_column(String(200), default="", nullable=False)
    # Synthetic/test knowledge bases are labelled as such on every result screen and report.
    is_test: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false", nullable=False)
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    documents: Mapped[list[RegulatoryDocument]] = relationship(back_populates="knowledge_base", cascade="all, delete-orphan")


class RegulatoryDocument(TimestampMixin, Base):
    __tablename__ = "regulatory_documents"
    id: Mapped[uuid.UUID] = uuid_pk()
    knowledge_base_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("knowledge_bases.id", ondelete="CASCADE"), nullable=False)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    authority: Mapped[str] = mapped_column(String(300), default="", nullable=False)
    document_type: Mapped[str] = mapped_column(String(40), default="regulation", nullable=False)
    version_label: Mapped[str] = mapped_column(String(80), default="", nullable=False)
    effective_date: Mapped[date | None] = mapped_column(Date)
    supersedes_document_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("regulatory_documents.id", ondelete="SET NULL"))
    status: Mapped[RegulatoryStatus] = mapped_column(_enum(RegulatoryStatus, "regulatory_status"), default=RegulatoryStatus.active, nullable=False)
    file_name: Mapped[str] = mapped_column(String(300), nullable=False)
    file_path: Mapped[str] = mapped_column(String(500), nullable=False)
    mime_type: Mapped[str] = mapped_column(String(120), nullable=False)
    file_size: Mapped[int] = mapped_column(BigInteger, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    page_count: Mapped[int | None] = mapped_column(Integer)
    processing_status: Mapped[ProcessingStatus] = mapped_column(_enum(ProcessingStatus, "processing_status"), default=ProcessingStatus.uploaded, nullable=False)
    processing_error: Mapped[str | None] = mapped_column(Text)
    extraction_status: Mapped[ExtractionStatus] = mapped_column(_enum(ExtractionStatus, "extraction_status"), default=ExtractionStatus.pending, nullable=False)
    extraction_error: Mapped[str | None] = mapped_column(Text)
    uploaded_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))

    knowledge_base: Mapped[KnowledgeBase] = relationship(back_populates="documents")
    provisions: Mapped[list[RegulatoryProvision]] = relationship(back_populates="document", cascade="all, delete-orphan", foreign_keys="RegulatoryProvision.document_id")
    chunks: Mapped[list[RegulatoryChunk]] = relationship(back_populates="document", cascade="all, delete-orphan")
    __table_args__ = (UniqueConstraint("knowledge_base_id", "sha256", name="uq_regdoc_kb_sha"),)


class RegulatoryChunk(Base):
    __tablename__ = "regulatory_chunks"
    id: Mapped[uuid.UUID] = uuid_pk()
    document_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("regulatory_documents.id", ondelete="CASCADE"), nullable=False)
    chunk_index: Mapped[int] = mapped_column(Integer, nullable=False)
    page_number: Mapped[int | None] = mapped_column(Integer)
    section_ref: Mapped[str | None] = mapped_column(String(120))
    text: Mapped[str] = mapped_column(Text, nullable=False)
    embedding: Mapped[list[float] | None] = mapped_column(Vector(EMBEDDING_DIM))
    search_vector: Mapped[Any] = mapped_column(TSVECTOR, Computed("to_tsvector('english', text)", persisted=True))
    document: Mapped[RegulatoryDocument] = relationship(back_populates="chunks")
    __table_args__ = (
        Index("ix_regchunk_doc_page", "document_id", "page_number"),
        Index("ix_regchunk_search", "search_vector", postgresql_using="gin"),
        Index("ix_regchunk_embedding", "embedding", postgresql_using="hnsw", postgresql_ops={"embedding": "vector_cosine_ops"}),
    )


class RegulatoryProvision(TimestampMixin, Base):
    __tablename__ = "regulatory_provisions"
    id: Mapped[uuid.UUID] = uuid_pk()
    document_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("regulatory_documents.id", ondelete="CASCADE"), nullable=False)
    knowledge_base_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("knowledge_bases.id", ondelete="CASCADE"), nullable=False)
    requirement_code: Mapped[str] = mapped_column(String(40), nullable=False)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    exact_text: Mapped[str] = mapped_column(Text, nullable=False)
    category: Mapped[str] = mapped_column(String(40), default="other", nullable=False)
    mandatory: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    requirement_type: Mapped[str] = mapped_column(String(40), default="qualitative", nullable=False)
    parameter_key: Mapped[str | None] = mapped_column(String(80))
    comparator: Mapped[str | None] = mapped_column(String(20))
    threshold_value: Mapped[float | None] = mapped_column(Float)
    threshold_value_max: Mapped[float | None] = mapped_column(Float)
    unit: Mapped[str | None] = mapped_column(String(40))
    # completeness_check only: groups of parameter keys; every group needs at least one stated value.
    required_parameters: Mapped[list[Any] | None] = mapped_column(JSONB)
    applicability_text: Mapped[str | None] = mapped_column(Text)
    applicability_condition: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    section_ref: Mapped[str | None] = mapped_column(String(120))
    page_number: Mapped[int | None] = mapped_column(Integer)
    effective_date: Mapped[date | None] = mapped_column(Date)
    status: Mapped[RegulatoryStatus] = mapped_column(_enum(RegulatoryStatus, "regulatory_status"), default=RegulatoryStatus.active, nullable=False)
    supersedes_provision_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("regulatory_provisions.id", ondelete="SET NULL"))
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    review_status: Mapped[ReviewStatus] = mapped_column(_enum(ReviewStatus, "review_status"), default=ReviewStatus.pending, nullable=False)
    ambiguous: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    extraction_confidence: Mapped[float | None] = mapped_column(Float)
    interpretation_notes: Mapped[str | None] = mapped_column(Text)
    source: Mapped[str] = mapped_column(String(20), default="llm_extracted", nullable=False)
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    review_notes: Mapped[str | None] = mapped_column(Text)

    document: Mapped[RegulatoryDocument] = relationship(back_populates="provisions", foreign_keys=[document_id])
    __table_args__ = (
        UniqueConstraint("knowledge_base_id", "requirement_code", name="uq_provision_kb_code"),
        Index("ix_provision_review_status", "review_status", "status"),
        Index("ix_provision_param", "parameter_key"),
        Index("ix_provision_doc", "document_id"),
    )


# ---------------------------------------------------------------------------
# Projects and mining plans
# ---------------------------------------------------------------------------
class Project(TimestampMixin, Base):
    __tablename__ = "projects"
    id: Mapped[uuid.UUID] = uuid_pk()
    owner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    plans: Mapped[list[MiningPlan]] = relationship(back_populates="project", cascade="all, delete-orphan")
    runs: Mapped[list[EvaluationRun]] = relationship(back_populates="project", cascade="all, delete-orphan")
    __table_args__ = (Index("ix_project_owner_created", "owner_id", "created_at"),)


class MiningPlan(TimestampMixin, Base):
    __tablename__ = "mining_plans"
    id: Mapped[uuid.UUID] = uuid_pk()
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    file_name: Mapped[str] = mapped_column(String(300), nullable=False)
    file_path: Mapped[str] = mapped_column(String(500), nullable=False)
    mime_type: Mapped[str] = mapped_column(String(120), nullable=False)
    file_size: Mapped[int] = mapped_column(BigInteger, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    page_count: Mapped[int | None] = mapped_column(Integer)
    processing_status: Mapped[ProcessingStatus] = mapped_column(_enum(ProcessingStatus, "processing_status"), default=ProcessingStatus.uploaded, nullable=False)
    processing_error: Mapped[str | None] = mapped_column(Text)
    uploaded_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    project: Mapped[Project] = relationship(back_populates="plans")
    chunks: Mapped[list[PlanChunk]] = relationship(back_populates="plan", cascade="all, delete-orphan")
    __table_args__ = (UniqueConstraint("project_id", "sha256", name="uq_plan_project_sha"),)


class PlanChunk(Base):
    __tablename__ = "plan_chunks"
    id: Mapped[uuid.UUID] = uuid_pk()
    plan_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("mining_plans.id", ondelete="CASCADE"), nullable=False)
    chunk_index: Mapped[int] = mapped_column(Integer, nullable=False)
    page_number: Mapped[int | None] = mapped_column(Integer)
    section_ref: Mapped[str | None] = mapped_column(String(120))
    text: Mapped[str] = mapped_column(Text, nullable=False)
    embedding: Mapped[list[float] | None] = mapped_column(Vector(EMBEDDING_DIM))
    search_vector: Mapped[Any] = mapped_column(TSVECTOR, Computed("to_tsvector('english', text)", persisted=True))
    plan: Mapped[MiningPlan] = relationship(back_populates="chunks")
    __table_args__ = (
        Index("ix_planchunk_plan_page", "plan_id", "page_number"),
        Index("ix_planchunk_search", "search_vector", postgresql_using="gin"),
        Index("ix_planchunk_embedding", "embedding", postgresql_using="hnsw", postgresql_ops={"embedding": "vector_cosine_ops"}),
    )


class DocumentPage(Base):
    """Full page text for both corpora, used for evidence verification and source viewing."""

    __tablename__ = "document_pages"
    id: Mapped[uuid.UUID] = uuid_pk()
    corpus: Mapped[str] = mapped_column(String(20), nullable=False)  # regulatory | plan
    document_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    page_number: Mapped[int] = mapped_column(Integer, nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    ocr: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    __table_args__ = (UniqueConstraint("corpus", "document_id", "page_number", name="uq_page"),)


# ---------------------------------------------------------------------------
# Evaluations
# ---------------------------------------------------------------------------
class EvaluationRun(TimestampMixin, Base):
    __tablename__ = "evaluation_runs"
    id: Mapped[uuid.UUID] = uuid_pk()
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    knowledge_base_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("knowledge_bases.id", ondelete="RESTRICT"), nullable=False)
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    name: Mapped[str] = mapped_column(String(200), default="", nullable=False)
    status: Mapped[RunStatus] = mapped_column(_enum(RunStatus, "run_status"), default=RunStatus.queued, nullable=False)
    current_stage: Mapped[str | None] = mapped_column(String(60))
    preferences: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)
    outcome: Mapped[str | None] = mapped_column(String(40))
    error: Mapped[str | None] = mapped_column(Text)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    project: Mapped[Project] = relationship(back_populates="runs")
    run_plans: Mapped[list[EvaluationRunPlan]] = relationship(cascade="all, delete-orphan")
    __table_args__ = (Index("ix_run_project_created", "project_id", "created_at"),)


class EvaluationRunPlan(Base):
    __tablename__ = "evaluation_run_plans"
    evaluation_run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("evaluation_runs.id", ondelete="CASCADE"), primary_key=True)
    plan_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("mining_plans.id", ondelete="CASCADE"), primary_key=True)
    eligible: Mapped[bool | None] = mapped_column(Boolean)
    overall_status: Mapped[str | None] = mapped_column(String(40))
    extraction_failed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)


class PlanExtractedField(Base):
    __tablename__ = "plan_extracted_fields"
    id: Mapped[uuid.UUID] = uuid_pk()
    evaluation_run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("evaluation_runs.id", ondelete="CASCADE"), nullable=False)
    plan_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("mining_plans.id", ondelete="CASCADE"), nullable=False)
    parameter_key: Mapped[str] = mapped_column(String(80), nullable=False)
    value_number: Mapped[float | None] = mapped_column(Float)
    value_text: Mapped[str | None] = mapped_column(Text)
    value_bool: Mapped[bool | None] = mapped_column(Boolean)
    unit: Mapped[str | None] = mapped_column(String(40))
    normalized_value: Mapped[float | None] = mapped_column(Float)
    normalized_unit: Mapped[str | None] = mapped_column(String(40))
    page_number: Mapped[int | None] = mapped_column(Integer)
    supporting_text: Mapped[str | None] = mapped_column(Text)
    confidence: Mapped[float | None] = mapped_column(Float)
    status: Mapped[str] = mapped_column(String(30), nullable=False)
    __table_args__ = (UniqueConstraint("evaluation_run_id", "plan_id", "parameter_key", name="uq_field_run_plan_param"),)


class AgentExecution(Base):
    __tablename__ = "agent_executions"
    id: Mapped[uuid.UUID] = uuid_pk()
    evaluation_run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("evaluation_runs.id", ondelete="CASCADE"), nullable=False)
    agent_name: Mapped[str] = mapped_column(String(60), nullable=False)
    plan_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("mining_plans.id", ondelete="SET NULL"))
    task: Mapped[str] = mapped_column(String(300), default="", nullable=False)
    status: Mapped[AgentStatus] = mapped_column(_enum(AgentStatus, "agent_status"), default=AgentStatus.pending, nullable=False)
    attempt: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    duration_ms: Mapped[int | None] = mapped_column(Integer)
    summary: Mapped[str | None] = mapped_column(Text)
    input_digest: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    output: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    __table_args__ = (Index("ix_agentexec_run_agent", "evaluation_run_id", "agent_name"),)


class WorkflowEvent(Base):
    __tablename__ = "workflow_events"
    id: Mapped[uuid.UUID] = uuid_pk()
    seq: Mapped[int] = mapped_column(BigInteger, Identity(always=True), nullable=False, unique=True)
    evaluation_run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("evaluation_runs.id", ondelete="CASCADE"), nullable=False)
    agent_name: Mapped[str | None] = mapped_column(String(60))
    event_type: Mapped[str] = mapped_column(String(40), nullable=False)
    message: Mapped[str] = mapped_column(Text, default="", nullable=False)
    payload: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    __table_args__ = (Index("ix_event_run_seq", "evaluation_run_id", "seq"),)


class ComplianceResultRow(Base):
    __tablename__ = "compliance_results"
    id: Mapped[uuid.UUID] = uuid_pk()
    evaluation_run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("evaluation_runs.id", ondelete="CASCADE"), nullable=False)
    plan_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("mining_plans.id", ondelete="CASCADE"), nullable=False)
    provision_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("regulatory_provisions.id", ondelete="CASCADE"), nullable=False)
    requirement_code: Mapped[str] = mapped_column(String(40), nullable=False)
    status: Mapped[str] = mapped_column(String(30), nullable=False)
    method: Mapped[str] = mapped_column(String(20), nullable=False)
    mandatory: Mapped[bool] = mapped_column(Boolean, nullable=False)
    reasoning: Mapped[str] = mapped_column(Text, default="", nullable=False)
    extracted_value: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    threshold: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    evidence: Mapped[list[Any]] = mapped_column(JSONB, default=list, nullable=False)
    needs_review: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    confidence: Mapped[float | None] = mapped_column(Float)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    __table_args__ = (UniqueConstraint("evaluation_run_id", "plan_id", "provision_id", name="uq_result_run_plan_prov"),)


class CostEvaluationRow(Base):
    __tablename__ = "cost_evaluations"
    id: Mapped[uuid.UUID] = uuid_pk()
    evaluation_run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("evaluation_runs.id", ondelete="CASCADE"), nullable=False)
    plan_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("mining_plans.id", ondelete="CASCADE"), nullable=False)
    currency: Mapped[str] = mapped_column(String(8), nullable=False)
    horizon_years: Mapped[float] = mapped_column(Float, nullable=False)
    capex: Mapped[float | None] = mapped_column(Float)
    opex_annual: Mapped[float | None] = mapped_column(Float)
    total_cost: Mapped[float | None] = mapped_column(Float)
    cost_per_tonne: Mapped[float | None] = mapped_column(Float)
    breakdown: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)
    technical_metrics: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)
    complete: Mapped[bool] = mapped_column(Boolean, nullable=False)
    missing_items: Mapped[list[Any]] = mapped_column(JSONB, default=list, nullable=False)
    rank: Mapped[int | None] = mapped_column(Integer)
    __table_args__ = (UniqueConstraint("evaluation_run_id", "plan_id", name="uq_cost_run_plan"),)


class RecommendationRow(Base):
    __tablename__ = "recommendations"
    id: Mapped[uuid.UUID] = uuid_pk()
    evaluation_run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("evaluation_runs.id", ondelete="CASCADE"), unique=True, nullable=False)
    outcome: Mapped[str] = mapped_column(String(40), nullable=False)
    recommended_plan_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("mining_plans.id", ondelete="SET NULL"))
    rationale: Mapped[str] = mapped_column(Text, default="", nullable=False)
    rejected: Mapped[list[Any]] = mapped_column(JSONB, default=list, nullable=False)
    savings: Mapped[list[Any]] = mapped_column(JSONB, default=list, nullable=False)
    strengths: Mapped[list[Any]] = mapped_column(JSONB, default=list, nullable=False)
    uncertainties: Mapped[list[Any]] = mapped_column(JSONB, default=list, nullable=False)
    narrative: Mapped[str] = mapped_column(Text, default="", nullable=False)
    narrative_source: Mapped[str] = mapped_column(String(20), default="template", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class Report(Base):
    __tablename__ = "reports"
    id: Mapped[uuid.UUID] = uuid_pk()
    evaluation_run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("evaluation_runs.id", ondelete="CASCADE"), nullable=False)
    file_path: Mapped[str] = mapped_column(String(500), nullable=False)
    file_size: Mapped[int] = mapped_column(BigInteger, nullable=False)
    generated_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
