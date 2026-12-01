# MineSage AI — Setup Guide

## Prerequisites

| Tool | Version | Notes |
|---|---|---|
| Python | 3.12 (3.11+) | backend |
| Node.js | 20+ (tested on 22) | frontend |
| PostgreSQL | 16+ with the `vector` extension | e.g. `brew install postgresql@16 pgvector` |
| Tesseract | optional | OCR for scanned PDFs (`brew install tesseract`, then `pip install -e ".[ocr]"`) |
| Gemini API key | required for real analysis | https://aistudio.google.com/ |

Docker users can skip the local installs: see [Docker](#docker).

## 1. Database

```bash
createdb minesage_ai
```

```bash
createdb minesage_ai_test
```

The migration enables the `vector` extension itself; your database user needs permission to create it (or run
`CREATE EXTENSION vector;` once as a superuser).

## 2. Backend

```bash
cd backend && python3.12 -m venv .venv && .venv/bin/pip install -e ".[dev]"
```

```bash
cd backend && cp .env.example .env
```

Edit `backend/.env`: set `DATABASE_URL`, `GEMINI_API_KEY`, and (for anything beyond local dev) `JWT_SECRET`.
Then apply migrations and start the API:

```bash
cd backend && .venv/bin/alembic upgrade head
```

```bash
cd backend && .venv/bin/uvicorn app.main:app --reload --port 8000
```

Check `http://localhost:8000/api/health` and the OpenAPI UI at `http://localhost:8000/docs`.

### Configuration reference (`backend/.env`)

| Variable | Default | Meaning |
|---|---|---|
| `ENVIRONMENT` | development | `production` makes `JWT_SECRET` mandatory |
| `DATABASE_URL` | `postgresql+psycopg://localhost:5432/minesage_ai` | SQLAlchemy URL |
| `JWT_SECRET` | dev-only fallback | Long random string in production |
| `ACCESS_TOKEN_MINUTES` | 720 | Token lifetime |
| `CORS_ORIGINS` | `["http://localhost:3000"]` | Frontend origins |
| `STORAGE_DIR` | `backend/storage` | Uploaded files and reports |
| `MAX_UPLOAD_MB` | 50 | Per-file limit |
| `LLM_PROVIDER` | gemini | `gemini` or `none` |
| `GEMINI_API_KEY` | — | Without it, ingestion and evaluations fail with an explicit message (nothing is simulated) |
| `GEMINI_MODEL` | gemini-3.8-flash | Structured-output model (must be available to your key; older models such as gemini-2.5-flash return 404 for new keys) |
| `GEMINI_FALLBACK_MODELS` | `["gemini-3.7-flash","gemini-3.5-flash","gemini-3.5-flash-lite"]` | Tried in order when the primary model is overloaded (503) or rate-limited (429) |
| `GEMINI_EMBEDDING_MODEL` | gemini-embedding-001 | 768-dim embeddings; if they fail, retrieval falls back to keyword search |
| `LLM_MAX_ATTEMPTS` | 3 | Retries for transient LLM errors |
| `BOOTSTRAP_ADMIN_EMAIL` / `_PASSWORD` | — | Creates an admin on first start if there are no users |

## 3. Frontend

```bash
cd frontend && npm install && cp .env.example .env.local
```

```bash
cd frontend && npm run dev
```

Open `http://localhost:3000`. `NEXT_PUBLIC_API_URL` in `.env.local` points at the backend.

## 4. First run walkthrough

1. **Create account** — the first account becomes admin.
2. **Regulations → New knowledge base**, then upload official regulatory PDFs/DOCX with title, authority, version, effective date.
3. Wait for *Processed* + *Extracted*, then **review provisions**: check exact text against the source page, fix
   structured thresholds/units, and approve. Only approved provisions are used.
4. **Projects → New project**, upload the mining plans to compare.
5. **New evaluation** → pick project, plans, knowledge base, preferences → **Start**.
6. Watch **Live agents**, then read **Compliance**, **Cost & technical**, **Recommendation**; download the PDF report.

## 5. Tests

```bash
cd backend && .venv/bin/pytest
```

- `tests/unit` — engines (units, compliance, gate, cost, ranking, conflicts, evidence) and agents. No database needed.
- `tests/e2e` — full API flow on PostgreSQL (`TEST_DATABASE_URL`, default `minesage_ai_test`; the schema is dropped and recreated).
- The LLM is replaced by `tests/fixtures/fixture_llm.py`, a clearly labelled rule-based test double reading
  synthetic documents (`tests/fixtures/documents.py`). It is never used by the application at runtime.

Frontend checks:

```bash
cd frontend && npm run lint && npx tsc --noEmit && npm run build
```

### UI QA without a Gemini key

`tests/fixtures/fixture_server.py` runs the real API with the fixture LLM **against the test database only**
(it refuses any database not ending in `_test`, and the UI shows a TEST MODE banner):

```bash
cd backend && .venv/bin/python -m tests.fixtures.fixture_server --reset
```

```bash
cd backend && .venv/bin/python -m tests.fixtures.seed_demo
```

The seed script uploads the Synthetic Test Criteria sheet (`tests/fixtures/data/MineSage_Synthetic_Test_Criteria.pdf`)
into a knowledge base flagged as a synthetic test, approves TEST-R01…R05, uploads Plans A/B/C and runs one
evaluation (expected: Plan C recommended, Plan B excluded on TEST-R03). Its test login is defined at the top of
`tests/fixtures/seed_demo.py`.

To load the criteria sheet into the real database as approved guidelines in one step (uses Gemini; safe to re-run):

```bash
cd backend && .venv/bin/python -m scripts.load_guidelines
```

To test with real Gemini manually instead, create a knowledge base with **Synthetic test knowledge base** ticked, upload the
same PDF, review/approve the five rules, then upload your Plans A/B/C.

## 6. Migrations

```bash
cd backend && .venv/bin/alembic revision --autogenerate -m "describe change"
```

```bash
cd backend && .venv/bin/alembic upgrade head
```

Review autogenerated files before applying (pgvector columns need `import pgvector.sqlalchemy`, already in the template).

## Docker

```bash
cp backend/.env.example .env
```

Set `GEMINI_API_KEY` and `JWT_SECRET` in that root `.env`, then:

```bash
docker compose up --build
```

Services: `db` (pgvector/pgvector:pg16), `backend` (runs migrations, then uvicorn on :8000), `frontend` (Next.js on :3000).
Uploaded files live in the `storage` volume, data in the `pgdata` volume.

## Production notes

- Set `ENVIRONMENT=production`, a strong `JWT_SECRET`, real `CORS_ORIGINS`, HTTPS in front of both services.
- Evaluations run in an in-process background thread; run **one** backend worker process (or move the runner to a
  job queue — see `docs/TASKS.md`). Runs interrupted by a restart are marked failed and can be resumed.
- Back up PostgreSQL and the storage directory together.
- Outputs are preliminary assessments, not regulatory approval; keep human review in the process.
