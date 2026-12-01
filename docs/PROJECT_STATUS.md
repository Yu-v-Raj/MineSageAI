# Project status (2026-12-01)

**State: feature-complete MVP, verified with synthetic data; not yet validated against the live Gemini API.**

## What works

- Backend: six agents on a LangGraph workflow, deterministic engines (units, compliance, gate, cost, ranking,
  conflicts), Gemini provider behind an LLM abstraction, document pipeline (PDF/DOCX, OCR when Tesseract is
  installed), hybrid retrieval (pgvector + full text), SSE event stream, PDF reports, JWT roles, audit log, migrations.
- Tests: 61 passing — 49 unit, 12 end-to-end on PostgreSQL, including the A/B/C reference scenario (Plan C
  recommended) and failure modes (all fail, missing evidence, missing cost, LLM outage, no LLM configured,
  conflicting provisions, hallucinated regulation, duplicate/invalid uploads, isolation and roles, re-approval on edit).
- Frontend: all 10 pages, built, type-checked and linted; walked through in the browser against real backend
  execution (fixture LLM on the test database).
- Docs: full set in `docs/` plus README; Docker Compose for db/backend/frontend.

## Known limitations

- Prompts and output schemas have not been exercised against the real Gemini model yet.
- Evaluations run in a background thread inside the API process (single worker); interrupted runs are resumable.
- The evidence viewer shows extracted page text, not the rendered PDF page.
- DOCX files have no fixed pages; page numbers are logical (40 paragraphs per page).

## Local environment notes

- Databases: `minesage_ai` (dev) and `minesage_ai_test` (tests / fixture server). A pre-existing `minesage`
  database on this machine belongs to another project and is not used.
- See `docs/SETUP_GUIDE.md` to run, and `docs/TASKS.md` for what's next.
