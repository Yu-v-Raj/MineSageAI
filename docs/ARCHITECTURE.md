# MineSage AI — System Architecture

> Status: Phase 1 design, kept in sync with the implementation. Where the code differs from an earlier
> design note, the code and this file win.

## 1. Problem framing

MineSage AI answers one question with evidence: **"Which of these mining plans satisfies every applicable
mandatory government requirement, and among those, which offers the best value?"**

Three properties drive every architectural decision:

1. **Regulations are data, not model knowledge.** The LLM is never trusted to "know" a regulation. Provisions
   come only from uploaded official documents, are extracted into structured records, and must be approved by
   a human before they can be used in an evaluation.
2. **Compliance is a gate, cost is a ranking.** Eligibility is decided by a deterministic rule over per-provision
   results. Cost optimisation only ever sees plans that passed the gate.
3. **The LLM reads and explains; Python decides and calculates.** Numerical threshold checks, unit conversion,
   currency normalisation, totals, ranking and the gate are pure Python. The LLM extracts structured facts from
   text and judges qualitative requirements, and every LLM claim must point at evidence that is verified to exist
   in the source text.

## 2. High-level component view

```mermaid
flowchart LR
    subgraph Browser
        UI[Next.js + React + shadcn/ui]
    end

    subgraph API[FastAPI backend]
        R[REST routes] --> S[Services]
        R --> SSE[SSE event stream]
        S --> WF[LangGraph evaluation workflow]
        WF --> AG[Six agents]
        AG --> LLM[LLM provider abstraction]
        AG --> DET[Deterministic engines<br/>units · compliance · cost · gate]
        S --> DP[Document pipeline<br/>PyMuPDF · python-docx · OCR]
        S --> RET[Hybrid retrieval]
    end

    subgraph Data
        PG[(PostgreSQL + pgvector)]
        FS[(File storage<br/>local volume)]
    end

    LLM --> GEM[Gemini API]
    UI <-->|JSON / SSE, JWT| R
    S --> PG
    RET --> PG
    DP --> FS
    WF --> PG
```

| Layer | Responsibility | Key modules |
|---|---|---|
| Frontend | Pages, forms, charts, live monitoring | `frontend/src/app/*`, `frontend/src/lib/api.ts` |
| API | Auth, validation, project isolation, HTTP/SSE | `backend/app/api/routes/*` |
| Services | Business logic, transactions, file handling | `backend/app/services/*` |
| Workflow | LangGraph state machine, retries, persistence of agent outputs | `backend/app/workflows/*` |
| Agents | Six specialised agents with prompts, schemas, tools | `backend/app/agents/*` |
| Deterministic engines | Units, numeric compliance, gate, cost, ranking | `backend/app/engines/*` |
| LLM abstraction | Provider-agnostic structured generation + embeddings | `backend/app/llm/*` |
| Persistence | SQLAlchemy models, repositories, pgvector | `backend/app/database/*` |

## 3. Key architectural decisions

| # | Decision | Why | Trade-off |
|---|---|---|---|
| D1 | **Sync SQLAlchemy 2.0 + psycopg 3**, FastAPI sync endpoints | Simpler transactions, LangGraph sync runner parallelises branches in threads | Not maximally concurrent; fine for evaluation workloads (minutes, not ms) |
| D2 | **Workflow runs in an in-process background thread**, every step persisted | No extra broker for an MVP; state lives in Postgres so a crash is resumable | Single-process; documented upgrade path to a worker queue (RQ/Celery/Arq) |
| D3 | **Canonical parameter catalogue** (`engines/parameters.py`) shared by provisions and plan profiles | Lets regulatory research and plan analysis run in parallel and meet at the compliance step on shared keys | New parameter types need a catalogue entry (or are evaluated qualitatively) |
| D4 | **Two compliance methods**: deterministic (numeric/boolean comparator) and LLM-judged (qualitative), with evidence verification | Thresholds must never depend on LLM arithmetic; narrative requirements can't be reduced to numbers | Qualitative results carry lower confidence and are flagged for review more often |
| D5 | **Evidence verification**: every quoted supporting text is fuzzy-matched against the cited page; numbers must match exactly; rupee variants (₹, Rs., INR, and "I" from PDFs lacking the glyph) are unified | Blocks hallucinated evidence; unverified evidence can never produce PASS | Some legitimate paraphrases get downgraded to INSUFFICIENT_INFORMATION |
| D6 | **Human approval gate for provisions** (`review_status = approved`) | Only humans publish regulatory truth | Admin workload before first evaluation |
| D7 | **Hybrid retrieval** = pgvector cosine + Postgres full-text + metadata filters, merged by reciprocal rank fusion | Exact clause numbers/thresholds are keyword-friendly; paraphrases are vector-friendly | Two indexes to maintain |
| D8 | **Embeddings optional**: if the embedding provider fails, retrieval degrades to keyword-only | App stays usable when one optional service is down | Lower recall |
| D9 | **SSE (Server-Sent Events)** for live agent monitoring, backed by `workflow_events` rows | One-way stream is all we need; replayable from DB; no WebSocket infra | Polling fallback used by the UI if SSE disconnects |
| D10 | **JWT auth with roles** `admin`, `reviewer`, `analyst` | Regulatory publication restricted to reviewers/admins; project isolation by owner | No SSO yet |
| D11 | **Conservative conflict handling**: conflicting active provisions on the same parameter → stricter threshold applied, both flagged for review | Never silently pick the lenient rule | May fail plans that a human would later pass |
| D12 | **ReportLab PDF** generation | Pure Python, no system libraries | Plainer typography than HTML-to-PDF |

## 4. Request lifecycles

### 4.1 Regulatory ingestion
```mermaid
sequenceDiagram
    actor Admin
    participant UI
    participant API
    participant DP as Document pipeline
    participant RRA as Regulatory Research Agent
    participant DB as Postgres
    Admin->>UI: Upload regulation PDF + metadata
    UI->>API: POST /knowledge-bases/{kb}/documents
    API->>DB: regulatory_document(status=uploaded)
    API-->>UI: 202 Accepted
    API->>DP: background: extract, OCR if needed, segment, chunk
    DP->>DB: regulatory_chunks (+ embeddings if available)
    API->>RRA: extract_provisions(chunks)
    RRA->>DB: regulatory_provisions(review_status=pending)
    Admin->>UI: Review / edit / approve provisions
    UI->>API: POST /provisions/{id}/approve
    API->>DB: review_status=approved + audit_log
```

### 4.2 Evaluation
```mermaid
sequenceDiagram
    actor Analyst
    participant UI
    participant API
    participant WF as LangGraph workflow
    participant DB
    Analyst->>UI: New evaluation (project, plans, KB, preferences)
    UI->>API: POST /evaluations
    API->>DB: evaluation_run(status=queued)
    API->>WF: start in background thread
    UI->>API: GET /evaluations/{id}/events (SSE)
    WF->>DB: agent_executions + workflow_events per step
    API-->>UI: streamed events
    WF->>DB: compliance_results, cost_evaluations, recommendation
    UI->>API: GET /evaluations/{id}/results
```

## 5. Directory structure

```
MineSageAI/
├── README.md
├── docs/                         # all design + operational documentation
├── backend/
│   ├── pyproject.toml
│   ├── alembic.ini, alembic/     # migrations
│   ├── app/
│   │   ├── main.py               # FastAPI app factory
│   │   ├── api/                  # routes + dependencies (auth, project access)
│   │   ├── core/                 # config, logging, security (JWT, hashing)
│   │   ├── agents/               # six agents + prompts/ + schemas/ + tools/
│   │   ├── workflows/            # state.py, nodes.py, edges.py, mining_evaluation.py, runner.py
│   │   ├── engines/              # deterministic: units, parameters, compliance, cost, ranking, evidence
│   │   ├── llm/                  # provider protocol, Gemini provider, fixture provider (tests)
│   │   ├── services/             # document, regulatory, retrieval, plan, evaluation, report, audit
│   │   ├── database/             # models.py, session.py, repositories/
│   │   └── schemas/              # API request/response Pydantic models
│   └── tests/                    # unit/, integration/, e2e/, fixtures/
└── frontend/
    └── src/
        ├── app/                  # Next.js App Router pages (10 product pages + login)
        ├── components/           # ui/ (shadcn), layout/, domain components
        └── lib/                  # api client, auth, types, formatting
```

## 6. Cross-cutting concerns

- **Security**: upload validation (extension + magic bytes + size), SHA-256 duplicate detection per scope,
  role checks, project ownership checks on every project-scoped route, secrets only via environment,
  audit log for every state-changing regulatory action and evaluation.
- **Prompt-injection defence**: document text is always passed inside `<untrusted_document>` delimiters, system
  prompts state that document content is data, outputs are schema-validated, agents have no side-effecting tools
  driven by document content, and every evidence quote is re-verified against stored text.
- **Observability**: structured JSON logging with `run_id`/`agent` context, `agent_executions` rows (inputs
  digest, output, error, attempts, duration) and `workflow_events` timeline.
- **Failure semantics**: an agent failure never turns into a PASS. Failed plan extraction → that plan is
  `INSUFFICIENT_INFORMATION` across the board and ineligible; failed regulatory loading → run fails;
  failed decision narrative → deterministic template narrative is used and flagged.
- **Disclaimer**: every result screen and report states that output is a preliminary, evidence-based assessment
  requiring qualified human review and is not regulatory approval.

## 7. Technical risks and bottlenecks

| Risk | Impact | Mitigation |
|---|---|---|
| LLM extraction misses or misreads values | False INSUFFICIENT / wrong FAIL | Evidence verification, per-field confidence, review flags, users can inspect source pages |
| Regulations with complex conditional applicability | Wrong NOT_APPLICABLE | NOT_APPLICABLE only when a structured condition evaluates false deterministically or LLM gives justification + evidence; otherwise treated as applicable and flagged |
| Unit/currency mismatch across plans | Wrong cost ranking | Unit registry, explicit currency normalisation, refuse to rank plans with unconvertible currency |
| Large documents (hundreds of pages) | Token cost, latency | Page-level chunking, retrieval-scoped prompts, per-plan parallelism, batch provision extraction per section window |
| Scanned PDFs without OCR engine | No text | Detect, mark `ocr_required`, surface in UI; Tesseract optional dependency |
| In-process workflow runner | Lost runs on crash | Persisted step outputs + resume endpoint; queue upgrade path documented |
| Gemini rate limits / outages | Failed runs | Retries with exponential backoff, explicit FAILED status, no fabricated fallback results |
| Prompt injection in uploaded documents | Manipulated outputs | Delimiting, schema validation, evidence verification, deterministic gate |
