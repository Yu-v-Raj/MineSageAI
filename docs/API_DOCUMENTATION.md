# MineSage AI — API Reference

Base URL: `http://localhost:8000/api`. Interactive docs with full request/response schemas: `http://localhost:8000/docs`
(OpenAPI JSON at `/openapi.json`).

## Conventions

- **Auth**: `Authorization: Bearer <JWT>` from `/auth/login` or `/auth/register`. The SSE endpoint also accepts
  `?access_token=` because browsers' `EventSource` cannot set headers.
- **Roles**: `analyst` (own projects), `reviewer` (+ regulatory upload/edit/approve), `admin` (everything, all projects, users).
- **Isolation**: project-scoped resources return **404** (not 403) for projects you don't own, so existence isn't leaked.
- **Errors**: `{"detail": "<message>"}`. 401 unauthenticated, 403 wrong role, 404 not found, 409 conflict
  (duplicate upload, used in an evaluation, already running), 422 validation (bad file, bad unit, KB without approved provisions).
- **Async work**: uploads return 201 immediately; processing/extraction runs in the background. Poll the resource's
  `processing_status` / `extraction_status`. Evaluations return 201 with `status: queued`; follow progress via SSE.

## Auth

| Method | Path | Role | Notes |
|---|---|---|---|
| POST | `/auth/register` | public | Creates an analyst; the first account on an empty system becomes admin |
| POST | `/auth/login` | public | `{email, password}` → `{access_token, user}` |
| GET | `/auth/me` | any | Current user |
| GET / POST | `/auth/users` | admin | List / create users with a role |

## Projects and mining plans

| Method | Path | Notes |
|---|---|---|
| GET / POST | `/projects` | List (own; admin sees all) / create `{name, description}` |
| GET / PATCH / DELETE | `/projects/{id}` | Delete cascades plans, files and evaluations |
| GET / POST | `/projects/{id}/plans` | Upload: multipart `file` (PDF/DOCX) + optional `name`. 409 if the same file (SHA-256) is already in the project |
| GET / DELETE | `/plans/{id}` | Delete refused (409) if the plan is part of an evaluation |
| POST | `/plans/{id}/reprocess` | Re-run text extraction (e.g. after installing OCR) |
| GET | `/plans/{id}/pages?page=N` | Stored page text used by agents and evidence checks |
| GET | `/plans/{id}/file` | Original file |

## Regulatory knowledge base

| Method | Path | Role | Notes |
|---|---|---|---|
| GET | `/regulations/parameters` | any | Parameter catalogue (keys, dimensions, canonical units) |
| GET / POST | `/regulations/knowledge-bases` | any / reviewer | `{name, description, jurisdiction, is_test}`; includes document and provision counts. `is_test` marks a synthetic test KB |
| GET / POST | `/regulations/knowledge-bases/{kb}/documents` | any / reviewer | Upload: multipart `file`, `title`, `authority`, `document_type`, `version_label`, `effective_date`, `supersedes_document_id` |
| GET / PATCH / DELETE | `/regulations/documents/{id}` | any / reviewer | PATCH metadata or `status` (active/superseded/repealed). Delete refused if provisions were used in evaluations |
| POST | `/regulations/documents/{id}/reextract` | reviewer | Re-runs ingestion; replaces only still-pending AI-extracted provisions |
| GET | `/regulations/documents/{id}/pages`, `/file` | any | Source text / original file |
| GET | `/regulations/knowledge-bases/{kb}/provisions` | any | Filters: `review_status`, `category`, `document_id`, `ambiguous`, `q` |
| POST | `/regulations/knowledge-bases/{kb}/provisions` | reviewer | Manual provision (needs `document_id`); starts `pending` |
| GET / PUT | `/regulations/provisions/{id}` | any / reviewer | PUT bumps `version` and resets to `pending`. Structured checks are validated (catalogue key, comparator, convertible unit; `completeness_check` needs `required_parameters` with known keys) → 422 otherwise |
| POST | `/regulations/provisions/{id}/approve`, `/reject` | reviewer | `{notes}`. Approving a provision with `supersedes_provision_id` marks the old one superseded |

## Evaluations

| Method | Path | Notes |
|---|---|---|
| POST | `/evaluations` | `{project_id, knowledge_base_id, plan_ids[1..20], name?, preferences}`. 422 if a plan isn't processed or the KB has no approved provisions |
| GET | `/evaluations?project_id=` | History, newest first |
| GET / DELETE | `/evaluations/{id}` | Run with per-plan `eligible` / `overall_status` |
| GET | `/evaluations/{id}/results` | Everything for the result screens (shape below) |
| GET | `/evaluations/{id}/agents?include_output=` | All agent executions |
| GET | `/evaluations/{id}/agents/{execution_id}` | One execution with its stored output |
| GET | `/evaluations/{id}/events/history?after=SEQ` | Persisted timeline (JSON) |
| GET | `/evaluations/{id}/events?after=SEQ` | **SSE** stream; event names = `event_type`; ends with `event: end` when the run is finished |
| POST | `/evaluations/{id}/resume` | Resume a failed/interrupted run |

`preferences` (all optional): `currency` (INR), `cost_basis` (`stated_total` | `computed`, default `stated_total`),
`horizon_years` (10), `discount_rate_pct` (0),
`cost_tie_tolerance_pct` (2), `tie_breakers` (`[{parameter_key, direction: asc|desc}]`), `exchange_rates`
(`{"USD": 83.0}` = units of `currency` per 1 USD), `evaluation_date`.

`/results` shape:

```jsonc
{
  "run": { /* evaluation incl. plans[] */ },
  "provisions": { "<provision_id>": { "requirement_code", "title", "exact_text", "document_title", "page_number", ... } },
  "compliance": { "<plan_id>": { "overall_status", "counts", "mandatory_counts", "compliance_percentage", "needs_review",
                                 "results": [{ "requirement_code", "status", "method", "mandatory", "reasoning",
                                               "extracted_value", "threshold", "evidence": [{ "page", "quote", "verified" }],
                                               "needs_review", "confidence" }] } },
  "profiles": { "<plan_id>": [{ "parameter_key", "value_number", "unit", "normalized_value", "page", "supporting_text", "status" }] },
  "cost": { "currency", "horizon_years", "ranking_basis", "tied_plan_ids", "commentary", "plans": [{ "total_cost", "rank", "complete", "missing_items", ... }] } | null,
  "recommendation": { "outcome": "RECOMMENDED|NO_ELIGIBLE_PLAN|INSUFFICIENT_COST_DATA", "recommended_plan_id", "rationale",
                      "rejected", "savings", "strengths", "uncertainties", "narrative", "narrative_source" } | null,
  "regulatory_context": { "conflicts", "excluded", "provision_count" },
  "warnings": [],
  "disclaimer": "..."
}
```

SSE event types: `run_started`, `stage_started`, `agent_started`, `agent_completed`, `agent_awaiting_review`,
`agent_failed`, `agent_skipped`, `warning`, `run_completed`, `run_failed`, then `end`.

## Reports, dashboard, system

| Method | Path | Notes |
|---|---|---|
| POST | `/evaluations/{id}/report` | Generates a PDF snapshot (finished runs only) |
| GET | `/evaluations/{id}/reports` | List generated reports |
| GET | `/evaluations/{id}/reports/{report_id}/download` | PDF file |
| GET | `/dashboard/summary` | Counts + recent audit activity (scoped to the user) |
| GET | `/system/status` | LLM provider/configured, OCR availability, upload limit |
| GET | `/health` | Unauthenticated; `{status, database}` |
