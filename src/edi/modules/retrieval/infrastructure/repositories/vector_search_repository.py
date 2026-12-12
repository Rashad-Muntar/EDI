
from sqlalchemy import select, tuple_
from sqlalchemy.orm import Session
from uuid import UUID
from edi.modules.ingestion.infrastructure.persistence.models import (
    DocumentChunkModel,
    DocumentModel,
)
from edi.modules.retrieval.domain.entities.retrieved_chunk import (
    RetrievedChunk,
)


class VectorSearchRepository:
    def __init__(self, session: Session):
        self.session = session

    def search(
        self,
        query_embedding: list[float],
        limit: int = 5,
    ) -> list[RetrievedChunk]:

        if len(query_embedding) != 384:
            raise ValueError(
                "Query embedding must have 384 dimensions."
            )

        if limit < 1:
            raise ValueError(
                "Limit must be greater than zero."
            )

        distance = DocumentChunkModel.embedding.cosine_distance(
            query_embedding
        )

        statement = (
            select(
                DocumentChunkModel.id,
                DocumentChunkModel.document_id,
                DocumentChunkModel.chunk_index,
                DocumentChunkModel.page_number,
                DocumentChunkModel.content,
                DocumentChunkModel.token_count,
                DocumentModel.filename,
                distance.label("distance"),
            )
            .join(
                DocumentModel,
                DocumentChunkModel.document_id
                == DocumentModel.id,
            )
            .order_by(distance)
            .limit(limit)
        )

        results = self.session.execute(
            statement
        ).mappings().all()

        return [
            RetrievedChunk(
                id=result["id"],
                document_id=result["document_id"],
                filename=result["filename"],
                chunk_index=result["chunk_index"],
                page_number=result["page_number"],
                content=result["content"],
                token_count=result["token_count"],
                similarity=1 - result["distance"],
                semantic_rank=rank,
                is_match=True,
            )
            for rank, result in enumerate(results, start=1)
        ]

    def expand_with_neighbors(
        self,
        results: list[RetrievedChunk],
        window: int = 1,
    ) -> list[RetrievedChunk]:

        if not results:
            return []

        if window < 0:
            raise ValueError(
                "Window cannot be negative."
            )

        matches = results[:3]

        chunk_ranges: dict[UUID, set[int]] = {}

        for match in matches:
            chunk_ranges.setdefault(
                match.document_id, set()
            ).update(
                range(
                    max(0, match.chunk_index - window),
                    match.chunk_index + window + 1,
                )
            )

        chunk_pairs = [
            (document_id, chunk_index)
            for document_id, indices in chunk_ranges.items()
            for chunk_index in indices
        ]

        statement = (
            select(
                DocumentChunkModel.id,
                DocumentChunkModel.document_id,
                DocumentChunkModel.chunk_index,
                DocumentChunkModel.page_number,
                DocumentChunkModel.content,
                DocumentChunkModel.token_count,
                DocumentModel.filename,
            )
            .join(
                DocumentModel,
                DocumentChunkModel.document_id
                == DocumentModel.id,
            )
            .where(
                tuple_(
                    DocumentChunkModel.document_id,
                    DocumentChunkModel.chunk_index,
                ).in_(chunk_pairs)
            )
            .order_by(
                DocumentChunkModel.document_id,
                DocumentChunkModel.chunk_index,
            )
        )

        expanded = self.session.execute(
            statement
        ).mappings().all()

        match_lookup = {
            match.id: match for match in matches
        }

        return [
            RetrievedChunk(
                id=chunk["id"],
                document_id=chunk["document_id"],
                filename=chunk["filename"],
                chunk_index=chunk["chunk_index"],
                page_number=chunk["page_number"],
                content=chunk["content"],
                token_count=chunk["token_count"],
                similarity=(
                    match_lookup[chunk["id"]].similarity
                    if chunk["id"] in match_lookup
                    else None
                ),
                semantic_rank=(
                    match_lookup[chunk["id"]].semantic_rank
                    if chunk["id"] in match_lookup
                    else None
                ),
                is_match=chunk["id"] in match_lookup,
            )
            for chunk in expanded
        ]


