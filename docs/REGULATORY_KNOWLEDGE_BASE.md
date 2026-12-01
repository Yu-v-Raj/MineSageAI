# MineSage AI — Regulatory Knowledge Base

The knowledge base (KB) is how official regulatory text becomes machine-checkable — without ever letting the
model invent a rule.

## Lifecycle of a provision

```mermaid
stateDiagram-v2
    [*] --> Uploaded: reviewer/admin uploads document
    Uploaded --> Processed: text extracted, chunked, embedded
    Uploaded --> OCRRequired: scanned, no OCR engine
    Processed --> Pending: Regulatory Research Agent extracts provisions
    Pending --> Approved: reviewer approves (optionally after editing)
    Pending --> Rejected: reviewer rejects
    Approved --> Pending: edited again (version++)
    Approved --> Superseded: newer provision supersedes it
    Approved --> [*]: used in evaluations (if active + effective)
```

## Pipeline

| # | Step | Implementation |
|---|---|---|
| 1 | Upload | `POST /knowledge-bases/{kb_id}/documents` (multipart + metadata). Reviewer/admin only |
| 2 | Validate | extension ∈ {pdf, docx}, magic bytes, ≤ `MAX_UPLOAD_MB`, SHA-256 duplicate check within KB |
| 3 | Extract text | PyMuPDF per page; python-docx paragraphs grouped into logical pages |
| 4 | OCR | if a PDF page has < 20 characters of text and Tesseract is available → OCR; otherwise `ocr_required` |
| 5 | Sections | regex headings (`Section 4.2`, `Rule 12(3)`, `4.2.1`, `CHAPTER IV`) tag each chunk with `section_ref` |
| 6 | Chunk | per page, ~1,200 characters with 150 overlap, never across pages (keeps citations exact) |
| 7 | Extract requirements | Regulatory Research Agent, section windows of ≤ 6 pages |
| 8 | Embeddings | Gemini `gemini-embedding-001` at 768 dims; skipped (keyword-only) if unavailable |
| 9 | Store chunks | `regulatory_chunks` with tsvector + vector |
| 10 | Store provisions | `regulatory_provisions` with `review_status = pending` |
| 11 | Human review | Knowledge page: approve / reject / edit; every action audited |
| 12 | Retrieval | Only `approved` + `active` + effective provisions feed evaluations |

## Requirement types

| Type | Checked by | Example |
|---|---|---|
| `numeric_threshold` | Python, after unit normalisation | TEST-R03: daily water requirement ≤ 90 kL/day |
| `boolean_requirement` | Python | An environmental management plan must be included |
| `completeness_check` | Python: every group of `required_parameters` needs one stated, verified value | TEST-R05: plan states annual production capacity **and** a cost estimate (`total_project_cost` or `capex` or `opex_annual`) |
| `qualitative` | Compliance agent, with quotes verified against the plan text | TEST-R01: safety programme incl. PPE and inspections |

A knowledge base can be flagged **synthetic test** (`is_test`). Every evaluation, results screen and PDF report
that uses it is labelled as a test, not a real regulatory determination.

## Versioning

- A regulatory document may declare `supersedes_document_id`; on approval the superseded document's status
  becomes `superseded`.
- A provision may declare `supersedes_provision_id`; when the new provision is approved, the old one becomes
  `superseded` and is excluded from new evaluations (but remains linked to historic results).
- Editing an approved provision bumps `version` and returns it to `pending` — it must be re-approved.
- `effective_date` in the future ⇒ excluded from evaluations dated before it (listed as "excluded: not yet
  effective" in the run's regulatory context).

## Retrieval

`services/retrieval_service.py::hybrid_search(corpus, query, filters, k)`:

1. Keyword: `ts_rank_cd(search_vector, websearch_to_tsquery('english', q))`.
2. Vector: `embedding <=> query_embedding` (cosine) if embeddings exist.
3. Reciprocal rank fusion (k = 60), metadata filters (document, category, page, status).

Every hit returns `document_id, document title, page_number, section_ref, text` so a citation is always
available. Exact thresholds are **never** read from retrieval results at evaluation time — they come from the
approved structured provision record.

## Authoring provisions manually

Reviewers can create provisions by hand (`source = manual`) for regulations that were not uploaded as files
or that the extractor missed. Manual provisions still require a source document reference and approval.

## What the system does not do

- It does not decide whether a regulation legally applies to a jurisdiction — the KB selection does.
- It does not treat its own interpretation notes as law: notes are displayed separately from `exact_text`.
- It does not provide regulatory approval; outputs are preliminary assessments for qualified review.
