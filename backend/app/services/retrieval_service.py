"""Hybrid retrieval: Postgres full-text + pgvector cosine, merged with reciprocal rank fusion."""

from __future__ import annotations

import uuid
from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.logging import get_logger
from app.database.models import DocumentPage, MiningPlan, PlanChunk, RegulatoryChunk, RegulatoryDocument
from app.llm.base import LLMError
from app.llm.provider import get_llm_provider

log = get_logger(__name__)
RRF_K = 60


@dataclass
class Hit:
    chunk_id: str
    document_id: str
    document_name: str
    page_number: int | None
    section_ref: str | None
    text: str
    score: float


def _rrf(rank_lists: list[list[uuid.UUID]]) -> dict[uuid.UUID, float]:
    scores: dict[uuid.UUID, float] = {}
    for ranks in rank_lists:
        for i, cid in enumerate(ranks):
            scores[cid] = scores.get(cid, 0.0) + 1.0 / (RRF_K + i + 1)
    return scores


def embed_query(text: str) -> list[float] | None:
    provider = get_llm_provider()
    if not provider.is_configured():
        return None
    try:
        return provider.embed([text], task="query")[0]
    except LLMError as exc:
        log.warning("Query embedding unavailable, using keyword-only retrieval: %s", exc)
        return None


def hybrid_search(
    db: Session,
    corpus: str,
    query: str,
    *,
    document_ids: list[uuid.UUID] | None = None,
    k: int = 6,
    query_embedding: list[float] | None = None,
    use_vectors: bool = True,
) -> list[Hit]:
    if corpus == "plan":
        Chunk, doc_fk, Doc, doc_name = PlanChunk, PlanChunk.plan_id, MiningPlan, MiningPlan.file_name
    elif corpus == "regulatory":
        Chunk, doc_fk, Doc, doc_name = RegulatoryChunk, RegulatoryChunk.document_id, RegulatoryDocument, RegulatoryDocument.title
    else:
        raise ValueError(corpus)

    filters = [doc_fk.in_(document_ids)] if document_ids else []
    pool = k * 4

    tsq = func.websearch_to_tsquery("english", query)
    kw_rows = db.execute(
        select(Chunk.id).where(Chunk.search_vector.op("@@")(tsq), *filters)
        .order_by(func.ts_rank_cd(Chunk.search_vector, tsq).desc()).limit(pool)
    ).scalars().all()
    # Fall back to OR-matching of terms when the AND query is too strict.
    if len(kw_rows) < k:
        terms = [t for t in "".join(c if c.isalnum() else " " for c in query).split() if len(t) > 2][:20]
        if terms:
            orq = func.to_tsquery("english", " | ".join(terms))
            extra = db.execute(
                select(Chunk.id).where(Chunk.search_vector.op("@@")(orq), *filters)
                .order_by(func.ts_rank_cd(Chunk.search_vector, orq).desc()).limit(pool)
            ).scalars().all()
            kw_rows = list(dict.fromkeys([*kw_rows, *extra]))

    rank_lists = [list(kw_rows)]
    if use_vectors:
        emb = query_embedding if query_embedding is not None else embed_query(query)
        if emb is not None:
            vec_rows = db.execute(
                select(Chunk.id).where(Chunk.embedding.is_not(None), *filters)
                .order_by(Chunk.embedding.cosine_distance(emb)).limit(pool)
            ).scalars().all()
            rank_lists.append(list(vec_rows))

    scores = _rrf(rank_lists)
    if not scores:
        return []
    top = sorted(scores, key=lambda c: scores[c], reverse=True)[:k]
    rows = db.execute(select(Chunk, doc_name).join(Doc, doc_fk == Doc.id).where(Chunk.id.in_(top))).all()
    by_id = {r[0].id: r for r in rows}
    hits = []
    for cid in top:
        if cid not in by_id:
            continue
        chunk, name = by_id[cid]
        hits.append(Hit(chunk_id=str(chunk.id), document_id=str(getattr(chunk, "plan_id", None) or getattr(chunk, "document_id", None)),
                        document_name=name, page_number=chunk.page_number, section_ref=chunk.section_ref, text=chunk.text, score=scores[cid]))
    return hits


def get_pages(db: Session, corpus: str, document_id: uuid.UUID) -> dict[int, str]:
    rows = db.execute(
        select(DocumentPage.page_number, DocumentPage.text)
        .where(DocumentPage.corpus == corpus, DocumentPage.document_id == document_id)
        .order_by(DocumentPage.page_number)
    ).all()
    return {r[0]: r[1] for r in rows}
