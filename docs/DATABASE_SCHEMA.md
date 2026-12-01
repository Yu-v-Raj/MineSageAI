# MineSage AI — Database Schema

PostgreSQL 16+ with the `vector` extension. All primary keys are UUIDs; all tables have `created_at`
(and `updated_at` where mutable). Models live in `backend/app/database/models.py`; migrations in
`backend/alembic/versions/`.

Regulatory data (knowledge bases, regulatory documents, chunks, provisions) is **kept separate** from
project data (projects, mining plans, plan chunks, extracted fields). Evaluations join the two by reference only.

## Entity-relationship diagram

```mermaid
erDiagram
    users ||--o{ projects : owns
    users ||--o{ audit_logs : performs

    knowledge_bases ||--o{ regulatory_documents : contains
    regulatory_documents ||--o{ regulatory_chunks : "split into"
    regulatory_documents ||--o{ regulatory_provisions : yields
    regulatory_documents |o--o{ regulatory_documents : supersedes
    regulatory_provisions |o--o{ regulatory_provisions : supersedes

    projects ||--o{ mining_plans : has
    mining_plans ||--o{ plan_chunks : "split into"
    mining_plans ||--o{ plan_extracted_fields : profile

    projects ||--o{ evaluation_runs : has
    knowledge_bases ||--o{ evaluation_runs : "evaluated against"
    evaluation_runs ||--o{ evaluation_run_plans : includes
    mining_plans ||--o{ evaluation_run_plans : "included in"
    evaluation_runs ||--o{ agent_executions : logs
    evaluation_runs ||--o{ workflow_events : streams
    evaluation_runs ||--o{ compliance_results : produces
    regulatory_provisions ||--o{ compliance_results : "checked by"
    evaluation_runs ||--o{ cost_evaluations : produces
    evaluation_runs ||--o| recommendations : concludes
    evaluation_runs ||--o{ reports : renders
```

## Tables

### users
| column | type | notes |
|---|---|---|
| id | uuid pk | |
| email | varchar(255) unique | lower-cased |
| full_name | varchar(255) | |
| password_hash | varchar(255) | PBKDF2-SHA256, 390k iterations |
| role | enum `admin`/`reviewer`/`analyst` | |
| is_active | bool | |

### projects
`id, owner_id → users, name, description, created_at, updated_at`. Index `(owner_id, created_at)`.
Isolation: analysts see only their own projects; admins see all.

### knowledge_bases
`id, name (unique), description, jurisdiction, is_test (synthetic test KB — results and reports are labelled as tests), created_by → users`. A named, versioned set of regulatory
documents an evaluation is run against (e.g. "State Minor Minerals Rules — 2026 consolidation").

### regulatory_documents
| column | notes |
|---|---|
| knowledge_base_id → knowledge_bases | |
| title, authority, document_type | type: regulation/notification/guideline/standard/amendment |
| version_label, effective_date | |
| supersedes_document_id → regulatory_documents | amendment chain |
| status | `active` / `superseded` / `repealed` |
| file_name, file_path, mime_type, file_size, sha256 | unique `(knowledge_base_id, sha256)` |
| page_count, processing_status, processing_error | `uploaded → processing → processed / failed / ocr_required` |
| extraction_status, extraction_error | `pending → running → completed / failed / skipped` |

### regulatory_chunks
`document_id, chunk_index, page_number, section_ref, text, token_count, embedding vector(768) null,
search_vector tsvector (generated)`. Indexes: HNSW on `embedding` (cosine), GIN on `search_vector`,
btree `(document_id, page_number)`.

### regulatory_provisions
| column | notes |
|---|---|
| document_id → regulatory_documents | |
| requirement_code | e.g. `REG-001`, unique per knowledge base |
| title, exact_text | `exact_text` is verbatim source wording |
| category | safety/environment/land_use/water/operations/equipment/reclamation/financial/other |
| mandatory | bool |
| requirement_type | numeric_threshold / boolean_requirement / completeness_check / qualitative |
| required_parameters (jsonb) | completeness_check only: groups of catalogue keys, any-of within a group |
| parameter_key, comparator, threshold_value, threshold_value_max, unit | structured check |
| applicability_text, applicability_condition (jsonb) | |
| section_ref, page_number, effective_date | |
| status | active / superseded / repealed |
| supersedes_provision_id → regulatory_provisions | |
| version | int, bumped on edit |
| review_status | pending / approved / rejected |
| ambiguous, extraction_confidence, interpretation_notes | |
| source | `llm_extracted` / `manual` |
| reviewed_by → users, reviewed_at, review_notes | |

Indexes: `(review_status, status)`, `(parameter_key)`, `(document_id)`.

### mining_plans
`project_id → projects, name, file_name, file_path, mime_type, file_size, sha256, page_count,
processing_status, processing_error, uploaded_by`. Unique `(project_id, sha256)`.

### plan_chunks
Same shape as `regulatory_chunks` but keyed by `plan_id`. Separate table so regulatory and plan corpora never mix.

### plan_extracted_fields
Profile produced by the Document Analysis agent per evaluation run:
`plan_id, evaluation_run_id, parameter_key, value_number, value_text, value_bool, unit, normalized_value,
normalized_unit, page_number, supporting_text, confidence, status`. Unique `(evaluation_run_id, plan_id, parameter_key)`.

### evaluation_runs
`project_id, knowledge_base_id, created_by, name, status (queued/running/completed/failed/cancelled),
current_stage, preferences jsonb, outcome, error, started_at, completed_at`. Index `(project_id, created_at)`.

### evaluation_run_plans
`evaluation_run_id, plan_id` (composite pk), `eligible bool null, overall_status, extraction_failed bool`.

### agent_executions
`evaluation_run_id, agent_name, plan_id null, task, status (pending/running/completed/failed/awaiting_review/skipped),
attempt, started_at, completed_at, duration_ms, summary, input_digest jsonb, output jsonb, error`.
Index `(evaluation_run_id, agent_name)`.

### workflow_events
`evaluation_run_id, seq (bigserial), agent_name, event_type (stage_started, agent_started, agent_completed,
agent_failed, info, warning, run_completed, run_failed), message, payload jsonb, created_at`.
Index `(evaluation_run_id, seq)` — the SSE stream reads `seq > last_seen`.

### compliance_results
`evaluation_run_id, plan_id, provision_id, requirement_code, status, method, mandatory, reasoning,
extracted_value jsonb, threshold jsonb, evidence jsonb [{document, page, quote, verified}], needs_review,
confidence`. Unique `(evaluation_run_id, plan_id, provision_id)`.

### cost_evaluations
`evaluation_run_id, plan_id, currency, horizon_years, capex, opex_annual, total_cost, cost_per_tonne,
breakdown jsonb, technical_metrics jsonb, complete, missing_items jsonb, rank`.

### recommendations
`evaluation_run_id (unique), outcome, recommended_plan_id null, rationale, rejected jsonb, savings jsonb,
strengths jsonb, uncertainties jsonb, narrative, narrative_source`.

### reports
`evaluation_run_id, file_path, file_size, generated_by, created_at`.

### audit_logs
`actor_id → users null, action, entity_type, entity_id, before jsonb, after jsonb, ip, created_at`.
Append-only; index `(entity_type, entity_id)`.

## JSON vs relational

Per-requirement results, cost evaluations and provisions are relational (queried, filtered, joined).
JSONB is used only for evidence arrays, breakdowns, preferences, and raw agent outputs where the shape is
validated by Pydantic before insert.
