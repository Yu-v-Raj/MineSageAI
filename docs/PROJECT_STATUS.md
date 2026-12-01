# Project status (2026-12-01)

**State: feature-complete MVP. Verified end to end with real Gemini on the Synthetic Test Criteria sheet and the
sample Plans A/B/C (A and C eligible, B fails TEST-R03, Plan C recommended at ₹10 cr).**

## What works

- Backend: six agents on a LangGraph workflow, deterministic engines (units, compliance, gate, cost, ranking,
  conflicts), Gemini provider behind an LLM abstraction, document pipeline (PDF/DOCX, OCR when Tesseract is
  installed), hybrid retrieval (pgvector + full text), SSE event stream, PDF reports, JWT roles, audit log, migrations.
- Tests: 68 passing — 55 unit, 13 end-to-end on PostgreSQL, including the Synthetic Test Criteria scenario (TEST-R01…R05; Plan C
  recommended) and failure modes (all fail, missing evidence, missing cost, LLM outage, no LLM configured,
  conflicting provisions, hallucinated regulation, duplicate/invalid uploads, isolation and roles, re-approval on edit).
- Frontend: all 10 pages, built, type-checked and linted; walked through in the browser against real backend
  execution (fixture LLM on the test database).
- Docs: full set in `docs/` plus README; Docker Compose for db/backend/frontend.

## Known limitations

- Only tested with synthetic documents so far. Gemini sometimes maps "must describe…" rules to yes/no checks
  instead of qualitative ones; reviewers can change the type when approving.
- During Gemini demand spikes the full Flash models return 503; the provider then falls back to
  `gemini-3.5-flash-lite` (lower quality). Re-run evaluations when the main model is available if results look weak.
- Evaluations run in a background thread inside the API process (single worker); interrupted runs are resumable.
- The evidence viewer shows extracted page text, not the rendered PDF page.
- DOCX files have no fixed pages; page numbers are logical (40 paragraphs per page).

## Local environment notes

- Databases: `minesage_ai` (dev) and `minesage_ai_test` (tests / fixture server). A pre-existing `minesage`
  database on this machine belongs to another project and is not used.
- See `docs/SETUP_GUIDE.md` to run, and `docs/TASKS.md` for what's next.
