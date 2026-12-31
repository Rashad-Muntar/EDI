from __future__ import annotations

import uuid

from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from app.modules.documents.models.document import Document, DocumentStatus
from app.modules.evaluation.dataset import DATASET_VERSION, EvaluationDocument
from app.modules.ingestion.extraction import PageText
from app.modules.ingestion.indexing import (
    INDEX_PROFILE,
    IndexedChunk,
    build_index,
    get_embedding_provider,
)
from app.modules.ingestion.models import DocumentChunk, ExtractedPage
from app.modules.users.models import User


def _index_documents(
    documents: tuple[EvaluationDocument, ...], size: int, overlap: int
) -> list[list[IndexedChunk]]:
    provider = get_embedding_provider()
    return [
        build_index([PageText(1, document.text)], provider=provider, size=size, overlap=overlap)
        for document in documents
    ]


async def index_corpus(
    db: AsyncSession,
    *,
    org_id: uuid.UUID,
    user_id: uuid.UUID,
    documents: tuple[EvaluationDocument, ...],
    size: int,
    overlap: int,
    indexed: list[list[IndexedChunk]] | None = None,
    namespace: uuid.UUID | None = None,
) -> tuple[dict[uuid.UUID, str], int]:
    """Populate a savepoint in a rollback-only outer transaction."""
    if indexed is None:
        indexed = await run_in_threadpool(_index_documents, documents, size, overlap)
    hidden_owner = uuid.uuid4()
    db.add(
        User(
            id=hidden_owner,
            email=f"benchmark-{hidden_owner.hex}@example.invalid",
            full_name="Synthetic benchmark source owner",
            password_hash="unusable",
            is_active=False,
        )
    )
    await db.flush()
    doc_ids = [
        uuid.uuid5(namespace or org_id, f"{DATASET_VERSION}:{document.id}")
        for document in documents
    ]
    db.add_all(
        Document(
            id=doc_id,
            organization_id=org_id,
            uploader_id=hidden_owner if document.restricted else user_id,
            original_filename=f"{document.id}.txt",
            status=DocumentStatus.INDEXED,
        )
        for doc_id, document in zip(doc_ids, documents, strict=True)
    )
    await db.flush()
    db.add_all(
        ExtractedPage(
            organization_id=org_id,
            document_id=doc_id,
            position=1,
            page_number=1,
            text=document.text,
        )
        for doc_id, document in zip(doc_ids, documents, strict=True)
    )
    await db.flush()
    model, revision, dimensions = INDEX_PROFILE
    db.add_all(
        DocumentChunk(
            organization_id=org_id,
            document_id=doc_id,
            position=position,
            source_position=1,
            source_start=chunk.source.start,
            source_end=chunk.source.end,
            text=chunk.source.text,
            embedding=chunk.embedding,
            embedding_model=model,
            embedding_revision=revision,
            embedding_dimensions=dimensions,
        )
        for doc_id, chunks in zip(doc_ids, indexed, strict=True)
        for position, chunk in enumerate(chunks, 1)
    )
    await db.commit()
    return dict(zip(doc_ids, (document.id for document in documents), strict=True)), sum(
        map(len, indexed)
    )
