
from sqlalchemy import select
from sqlalchemy.orm import Session

from edi.modules.ingestion.infrastructure.persistence.models import (
    DocumentChunkModel,
    DocumentModel,
)


class VectorSearchRepository:

    def __init__(self, session: Session):
        self.session = session

    def search(
        self,
        query_embedding: list[float],
        limit: int = 5,
    ) -> list[dict]:

        if len(query_embedding) != 384:
            raise ValueError(
                "Query embedding must have 384 dimensions."
            )

        if limit < 1:
            raise ValueError("Limit must be greater than zero.")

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
                DocumentChunkModel.document_id == DocumentModel.id,
            )
            .order_by(distance)
            .limit(limit)
        )

        results = self.session.execute(statement).mappings().all()

        return [
            {
                **dict(result),
                "similarity": 1 - result["distance"],
            }
            for result in results
        ]

    def expand_with_neighbors(
        self,
        results: list[dict],
        window: int = 1,
    ) -> list[dict]:
        if not results:
            return []

        if window < 0:
            raise ValueError("Window cannot be negative.")

        # Expand only the strongest three semantic matches.
        matches = results[:3]

        ranges: dict = {}

        for result in matches:
            document_id = result["document_id"]
            chunk_index = result["chunk_index"]

            if document_id not in ranges:
                ranges[document_id] = set()

            ranges[document_id].update(
                range(
                    max(0, chunk_index - window),
                    chunk_index + window + 1,
                )
            )

        # Retrieve all matching and neighboring chunks.
        from edi.modules.ingestion.infrastructure.persistence.models import (
            DocumentChunkModel,
            DocumentModel,
        )

        from sqlalchemy import select, tuple_

        conditions = [
            (
                DocumentChunkModel.document_id == document_id,
                DocumentChunkModel.chunk_index.in_(chunk_indices),
            )
            for document_id, chunk_indices in ranges.items()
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
                DocumentChunkModel.document_id == DocumentModel.id,
            )
            .where(
                tuple_(
                    DocumentChunkModel.document_id,
                    DocumentChunkModel.chunk_index,
                ).in_(
                    [
                        (document_id, index)
                        for document_id, indices in ranges.items()
                        for index in indices
                    ]
                )
            )
            .order_by(
                DocumentChunkModel.document_id,
                DocumentChunkModel.chunk_index,
            )
        )

        expanded = self.session.execute(statement).mappings().all()

        matched_ids = {result["id"] for result in matches}

        return [
            {
                **dict(chunk),
                "is_match": chunk["id"] in matched_ids,
                "similarity": next(
                    (
                        match["similarity"]
                        for match in matches
                        if match["id"] == chunk["id"]
                    ),
                    None,
                ),
            }
            for chunk in expanded
        ]
