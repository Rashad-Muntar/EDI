from __future__ import annotations

import uuid
from datetime import datetime
from time import perf_counter
from typing import Any

from sqlalchemy import (
    ColumnElement,
    Select,
    and_,
    func,
    literal_column,
    select,
    text,
    tuple_,
    union_all,
)
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from app.core.errors import DependencyUnavailableError, ValidationError
from app.modules.auth.service import AuthContext
from app.modules.documents.models.document import Document, DocumentStatus
from app.modules.documents.service import document_content_scope
from app.modules.ingestion.indexing import IndexingError, embed_search_query
from app.modules.ingestion.models import DocumentChunk, ExtractedPage
from app.modules.retrieval.schemas import SearchHit, SearchRequest

RRF_RANK_CONSTANT = 60
HYBRID_CANDIDATE_MULTIPLIER = 4
type SourceKey = tuple[uuid.UUID, int]


def _rank_candidates(candidates: Select[Any], *, descending: bool) -> Select[Any]:
    bounded = candidates.subquery()
    relevance = bounded.c.relevance.desc() if descending else bounded.c.relevance.asc()
    rank = func.row_number().over(order_by=(relevance, bounded.c.document_id, bounded.c.position))
    return select(
        bounded.c.document_id,
        bounded.c.position,
        (1.0 / (RRF_RANK_CONSTANT + rank)).label("score"),
    )


def _search_statement(
    scope: tuple[ColumnElement[bool], ...],
    org_id: uuid.UUID,
    request: SearchRequest,
    vector: list[float] | None,
    document_ids: frozenset[uuid.UUID] | None,
) -> Select[uuid.UUID, str | None, int, int, int | None, int, int, str, datetime]:
    chunk = DocumentChunk
    # Apply the content ACL inside each candidate query, before limits or fusion.
    candidates = (
        select(chunk.document_id, chunk.position)
        .join(
            Document,
            and_(
                Document.organization_id == chunk.organization_id, Document.id == chunk.document_id
            ),
        )
        .where(chunk.organization_id == org_id, Document.status == DocumentStatus.INDEXED, *scope)
        .limit(
            request.limit * HYBRID_CANDIDATE_MULTIPLIER
            if request.mode == "hybrid"
            else request.limit
        )
    )
    if document_ids is not None:
        candidates = candidates.where(chunk.document_id.in_(sorted(document_ids)))
    rankings = []
    if request.mode != "semantic":
        english: ColumnElement[str] = literal_column("'english'::regconfig")
        lexemes = func.to_tsvector(english, chunk.text)
        query = func.websearch_to_tsquery(english, request.query)
        relevance = func.ts_rank_cd(lexemes, query)
        keyword = (
            candidates.add_columns(relevance.label("relevance"))
            .where(lexemes.bool_op("@@")(query))
            .order_by(relevance.desc(), chunk.document_id, chunk.position)
        )
        rankings.append(_rank_candidates(keyword, descending=True))
    if vector is not None:
        distance = chunk.embedding.cosine_distance(vector)
        nearest = candidates.add_columns(distance.label("relevance")).order_by(distance)
        if document_ids is not None:
            nearest = nearest.order_by(chunk.document_id, chunk.position)
        rankings.append(_rank_candidates(nearest, descending=False))

    ranked = (union_all(*rankings) if len(rankings) > 1 else rankings[0]).subquery()
    top_hits = (
        select(ranked.c.document_id, ranked.c.position, func.sum(ranked.c.score).label("score"))
        .group_by(ranked.c.document_id, ranked.c.position)
        .order_by(func.sum(ranked.c.score).desc(), ranked.c.document_id, ranked.c.position)
        .limit(request.limit)
        .subquery()
    )
    return (
        _source_hits()
        .join(
            top_hits,
            and_(
                chunk.document_id == top_hits.c.document_id, chunk.position == top_hits.c.position
            ),
        )
        .where(chunk.organization_id == org_id)
        .order_by(top_hits.c.score.desc(), top_hits.c.document_id, top_hits.c.position)
    )


def _source_hits() -> Select[uuid.UUID, str | None, int, int, int | None, int, int, str, datetime]:
    chunk = DocumentChunk
    return (
        select(
            chunk.document_id,
            Document.original_filename.label("filename"),
            chunk.position.label("chunk_position"),
            chunk.source_position,
            ExtractedPage.page_number,
            chunk.source_start,
            chunk.source_end,
            chunk.text.label("passage"),
            Document.updated_at.label("document_updated_at"),
        )
        .select_from(chunk)
        .join(
            Document,
            and_(
                Document.organization_id == chunk.organization_id, Document.id == chunk.document_id
            ),
        )
        .join(
            ExtractedPage,
            and_(
                ExtractedPage.organization_id == chunk.organization_id,
                ExtractedPage.document_id == chunk.document_id,
                ExtractedPage.position == chunk.source_position,
            ),
        )
    )


async def load_readable_search_hits(
    db: AsyncSession, *, actor: AuthContext, org_id: uuid.UUID, keys: list[SourceKey]
) -> dict[SourceKey, SearchHit]:
    """Resolve source references against the current index and document permissions."""
    scope = document_content_scope(actor, org_id)
    if not keys:
        return {}
    statement = _source_hits().where(
        DocumentChunk.organization_id == org_id,
        Document.status == DocumentStatus.INDEXED,
        tuple_(DocumentChunk.document_id, DocumentChunk.position).in_(keys),
        *scope,
    )
    try:
        rows = await db.execute(statement)
    except SQLAlchemyError:
        raise DependencyUnavailableError(
            "The document search index is unavailable.", code="SEARCH_INDEX_UNAVAILABLE"
        ) from None
    return {
        (row.document_id, row.chunk_position): SearchHit.model_validate(row)
        for row in rows.mappings()
    }


async def search_documents(
    db: AsyncSession,
    *,
    actor: AuthContext,
    org_id: uuid.UUID,
    request: SearchRequest,
    document_ids: frozenset[uuid.UUID] | None = None,
    timings: dict[str, float] | None = None,
) -> list[SearchHit]:
    scope = document_content_scope(actor, org_id)
    if "\x00" in request.query:
        raise ValidationError("Search query contains an invalid character.")

    vector = None
    try:
        if request.mode != "keyword":
            # Release the auth transaction while CPU inference runs off the event loop.
            await db.rollback()
            embedding_started = perf_counter()
            vector = await run_in_threadpool(embed_search_query, request.query)
            if timings is not None:
                timings["query_embedding_ms"] = (perf_counter() - embedding_started) * 1000
        database_started = perf_counter()
        if vector is not None:
            # Let pgvector continue scanning when the ACL excludes nearer candidates.
            await db.execute(text("SET LOCAL hnsw.iterative_scan = strict_order"))
        rows = await db.execute(_search_statement(scope, org_id, request, vector, document_ids))
        if timings is not None:
            timings["retrieval_database_ms"] = (perf_counter() - database_started) * 1000
    except IndexingError as exc:
        if exc.code == "EMBEDDING_INPUT_LIMIT":
            raise ValidationError("Search query exceeds the embedding token limit.") from None
        raise DependencyUnavailableError(
            "The local search embedding model is unavailable.", code="SEARCH_EMBEDDING_UNAVAILABLE"
        ) from None
    except SQLAlchemyError:
        raise DependencyUnavailableError(
            "The document search index is unavailable.", code="SEARCH_INDEX_UNAVAILABLE"
        ) from None
    return [SearchHit.model_validate(row) for row in rows.mappings()]
