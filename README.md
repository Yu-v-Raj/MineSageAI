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

## Quick start

```bash
docker compose up --build
```

or run locally — see **[docs/SETUP_GUIDE.md](docs/SETUP_GUIDE.md)**. Then open http://localhost:3000; the first
account you create becomes the administrator.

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
