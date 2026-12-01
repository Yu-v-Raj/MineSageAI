# Tasks

## Completed

- [x] Phase 1 — architecture, agent, workflow, KB, database and UI/UX design docs
- [x] Phase 2 — FastAPI foundation, config, JSON logging, JWT auth + roles, Alembic, Next.js shell and design system
- [x] Phase 3 — regulatory ingestion (PDF/DOCX/OCR-ready), section-aware chunking, embeddings, provision extraction with verbatim verification, human review, versioning/supersession, hybrid retrieval
- [x] Phase 4 — plan upload (multi-file, duplicate detection), processing, profile extraction with evidence verification and unit normalisation
- [x] Phase 5 — six agents, prompts, schemas, tools, LangGraph graph with parallel branches, recorder, retries, resume
- [x] Phase 6 — deterministic compliance, applicability, conflict detection, gate, cost, ranking, recommendation
- [x] Phase 7 — all 10 UI pages wired to real APIs; SSE live monitoring; evidence drill-down; charts; PDF reports; history comparison
- [x] Phase 8 — 68 backend tests (unit + PostgreSQL end-to-end), frontend lint/type-check/build, browser walkthrough
- [x] Phase 9 — README, API docs, setup guide, Docker Compose

## Pending

- [x] Verified with real Gemini on the Synthetic Test Criteria and sample Plans A/B/C (expected outcome reproduced)
- [ ] Run against genuine regulatory documents and tune prompts/schemas
- [ ] Move the evaluation runner to a job queue (e.g. RQ/Arq) for multi-worker deployments
- [ ] Refresh tokens / SSO; login rate limiting
- [ ] Project sharing (project members) — currently owner + admin only
- [ ] Frontend automated tests (Playwright) for the main flows
- [ ] Original-PDF page rendering in the evidence viewer (currently shows stored extracted text)
- [ ] Extend the parameter catalogue as real regulations require new deterministic checks

## Blocked

- None.
