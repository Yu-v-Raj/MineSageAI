# MineSage AI

Multi-agent platform that evaluates competing **mining plans** against **official government regulations** and
recommends the most cost-effective plan **that satisfies every applicable mandatory requirement**.

> Outputs are preliminary, evidence-based assessments for qualified human review — not regulatory approval.

## How it decides

1. Official regulatory documents are uploaded, split into structured provisions by the Regulatory Research agent,
   and **approved by a human reviewer**. Nothing the AI extracts is used until it is approved.
2. Each mining plan is analysed independently into a profile of values, each with a verbatim quote and page number
   that is **verified against the document text**.
3. Every plan is checked against every applicable provision: numeric and yes/no rules in **Python**, qualitative
   rules by the Compliance agent with **verified quotes**. Missing evidence is `INSUFFICIENT_INFORMATION`, never a pass.
4. A deterministic **compliance gate** removes any plan with a mandatory `FAIL` or `INSUFFICIENT_INFORMATION`.
5. Only eligible plans are costed (capex + opex over a common horizon, unit- and currency-normalised in Python)
   and ranked; near-ties are broken by technical criteria.
6. The Decision agent explains the deterministic result. If nothing passes: **NO ELIGIBLE PLAN**.

```mermaid
flowchart LR
    I[Orchestrator: initialise] --> R[Regulatory Research]
    I --> D[Document Analysis · per plan]
    R --> C[Compliance Scrutiny]
    D --> C
    C --> G{{Compliance gate}}
    G -->|eligible| T[Technical & Cost]
    G -->|none eligible| X[Decision]
    T --> X --> F[Report + dashboard]
```

## Stack

FastAPI · SQLAlchemy · Alembic · PostgreSQL + pgvector · LangGraph · Gemini (behind a provider abstraction) ·
PyMuPDF / python-docx / optional Tesseract OCR · ReportLab · Next.js 16 · React 19 · Tailwind · shadcn/ui · Recharts.

## Run locally

### Prerequisites

- **Python 3.11+** (3.12 recommended)
- **Node.js 20+** and npm
- **PostgreSQL 16+** with the **pgvector** extension (macOS: `brew install postgresql@16 pgvector`; Ubuntu: `sudo apt install postgresql postgresql-16-pgvector`)
- A **Gemini API key** from https://aistudio.google.com/apikey
- Optional: **Tesseract** for scanned PDFs (`brew install tesseract` / `sudo apt install tesseract-ocr`)

### 1. Clone and create the database

```bash
git clone <your-repo-url> MineSageAI && cd MineSageAI
```

```bash
createdb minesage_ai
```

(For the test suite, also `createdb minesage_ai_test`.)

### 2. Backend (FastAPI) — terminal 1

```bash
cd backend
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"        # add ",ocr" inside the brackets if Tesseract is installed
cp .env.example .env
```

Edit `backend/.env` and set at least:

```ini
DATABASE_URL=postgresql+psycopg://localhost:5432/minesage_ai   # add user:password@ if your Postgres needs it
GEMINI_API_KEY=your-key-here
```

Then create the tables and start the API:

```bash
.venv/bin/alembic upgrade head
.venv/bin/uvicorn app.main:app --reload --port 8000
```

Check http://localhost:8000/api/health → `{"status":"ok","database":true}`. API docs: http://localhost:8000/docs.

### 3. Frontend (Next.js) — terminal 2

```bash
cd frontend
npm install
cp .env.example .env.local     # NEXT_PUBLIC_API_URL=http://localhost:8000
npm run dev
```

Open **http://localhost:3000** and click **Create account**. The first account on a fresh database becomes the administrator.

### 4. Load the guidelines and run an evaluation

Load the bundled Synthetic Test Criteria sheet (TEST-R01…R05) as an approved knowledge base:

```bash
cd backend && .venv/bin/python -m scripts.load_guidelines
```

Then in the app:

1. **Projects → New project**.
2. Upload your mining plans (PDF/DOCX) on the project page and wait until each shows *Processed*.
3. **New evaluation** → pick the project, plans and the *MineSage Synthetic Test Criteria* knowledge base → **Start**.
4. Watch **Live agents**, then read **Compliance**, **Cost & technical** and **Recommendation**, and download the PDF report.

To use your own regulations instead, go to **Regulations → New knowledge base**, upload the documents, and review and approve the extracted provisions. Only approved provisions are used.

### Troubleshooting

| Symptom | Fix |
|---|---|
| `extension "vector" is not available` | Install pgvector for your PostgreSQL version, then re-run `alembic upgrade head` |
| Gemini `404 … no longer available` | Set `GEMINI_MODEL` in `backend/.env` to a model your key lists (default `gemini-3.8-flash`) |
| Gemini `503`/`429` | Temporary overload or quota; the app falls back through `GEMINI_FALLBACK_MODELS`, or retry later |
| Frontend shows "Cannot reach the MineSage API" | Make sure the backend is running on port 8000 and `NEXT_PUBLIC_API_URL` matches |
| Scanned PDF marked *OCR required* | Install Tesseract and `pip install -e ".[ocr]"`, then use *Reprocess* |

Docker alternative (untested so far): `cp backend/.env.example .env`, set `GEMINI_API_KEY` and `JWT_SECRET`, then
`docker compose up --build`. Full configuration reference: **[docs/SETUP_GUIDE.md](docs/SETUP_GUIDE.md)**.

## Repository layout

```
backend/   FastAPI app (app/), Alembic migrations, tests (unit + PostgreSQL end-to-end)
frontend/  Next.js app: dashboard, projects, documents, evaluation wizard, live agents, results, regulations
docs/      design and operations documentation
```

## Documentation

| Document | Contents |
|---|---|
| [ARCHITECTURE](docs/ARCHITECTURE.md) | Components, decisions, risks |
| [AGENT_DESIGN](docs/AGENT_DESIGN.md) | The six agents, their contracts and failure behaviour |
| [WORKFLOW_DOCUMENTATION](docs/WORKFLOW_DOCUMENTATION.md) | LangGraph graph, shared state, gate, resume |
| [REGULATORY_KNOWLEDGE_BASE](docs/REGULATORY_KNOWLEDGE_BASE.md) | Ingestion, review, versioning, retrieval |
| [DATABASE_SCHEMA](docs/DATABASE_SCHEMA.md) | Tables and relationships |
| [API_DOCUMENTATION](docs/API_DOCUMENTATION.md) | REST + SSE endpoints |
| [UI_UX_DESIGN](docs/UI_UX_DESIGN.md) | Design system and pages |
| [SETUP_GUIDE](docs/SETUP_GUIDE.md) | Install, configure, test, deploy |
| [PROJECT_STATUS](docs/PROJECT_STATUS.md) · [TASKS](docs/TASKS.md) | Where things stand |

## Tests

```bash
cd backend && .venv/bin/pytest
```

The test guidelines are the **MineSage AI Synthetic Test Criteria** sheet
([backend/tests/fixtures/data/MineSage_Synthetic_Test_Criteria.pdf](backend/tests/fixtures/data/MineSage_Synthetic_Test_Criteria.pdf)),
five invented rules TEST-R01…R05 (safety programme, dust/sediment management, water ≤ 90 kL/day, closure/reclamation,
production capacity + cost estimate stated). The end-to-end tests upload that PDF and check its expected outcomes:
Plan A (80 kL/day, ₹12 cr) and Plan C (75 kL/day, ₹10 cr) eligible; Plan B (95 kL/day, ₹9 cr) fails TEST-R03 and is
excluded before cost ranking → **Plan C recommended**. These rules are not real regulations.
