"""Database tools used by the Document Analysis and Compliance Scrutiny agents."""

from __future__ import annotations

import uuid

from app.agents.compliance_scrutiny import Excerpt, Retriever
from app.database.session import session_scope
from app.services.retrieval_service import get_pages, hybrid_search


def load_plan_pages(plan_id: uuid.UUID) -> dict[int, str]:
    with session_scope() as db:
        return get_pages(db, "plan", plan_id)


def make_plan_retriever(plan_id: uuid.UUID, use_vectors: bool = True) -> Retriever:
    def retrieve(query: str, k: int) -> list[Excerpt]:
        with session_scope() as db:
            hits = hybrid_search(db, "plan", query, document_ids=[plan_id], k=k, use_vectors=use_vectors)
        return [Excerpt(page=h.page_number, text=h.text) for h in hits]

    return retrieve
