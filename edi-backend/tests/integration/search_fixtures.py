from __future__ import annotations

import os
import uuid
from collections.abc import AsyncGenerator

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.modules.documents.models.document import Document, DocumentStatus
from app.modules.ingestion.extraction import PageText
from app.modules.ingestion.indexing import (
    INDEX_PROFILE,
    build_index,
    get_embedding_provider,
)
from app.modules.ingestion.models import DocumentChunk, ExtractedPage


@pytest.fixture
async def postgres_search_session() -> AsyncGenerator[AsyncSession, None]:
    url = os.environ.get("EDI_SEARCH_TEST_DATABASE_URL")
    if not url:
        pytest.skip("EDI_SEARCH_TEST_DATABASE_URL must point to a migrated PostgreSQL test DB.")
    engine = create_async_engine(url)
    try:
        async with engine.connect() as conn, conn.begin() as transaction:
            async with AsyncSession(
                bind=conn, expire_on_commit=False, join_transaction_mode="create_savepoint"
            ) as session:
                yield session
            await transaction.rollback()
    finally:
        await engine.dispose()


async def login_headers(client: httpx.AsyncClient, email: str, password: str) -> dict[str, str]:
    response = await client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


async def add_indexed_document(
    db: AsyncSession,
    *,
    org_id: uuid.UUID,
    uploader_id: uuid.UUID,
    name: str,
    passage: str,
    status: DocumentStatus = DocumentStatus.INDEXED,
    page_number: int | None = 7,
) -> uuid.UUID:
    document_id = uuid.uuid4()
    source = PageText(page_number, passage)
    [chunk] = build_index([source], provider=get_embedding_provider(), size=192, overlap=32)
    model, revision, dimensions = INDEX_PROFILE
    db.add(
        Document(
            id=document_id,
            organization_id=org_id,
            uploader_id=uploader_id,
            original_filename=name,
            status=status,
        )
    )
    await db.flush()
    db.add(
        ExtractedPage(
            organization_id=org_id,
            document_id=document_id,
            position=1,
            page_number=source.page_number,
            text=source.text,
        )
    )
    await db.flush()
    db.add(
        DocumentChunk(
            organization_id=org_id,
            document_id=document_id,
            position=1,
            source_position=chunk.source.page_position,
            source_start=chunk.source.start,
            source_end=chunk.source.end,
            text=chunk.source.text,
            embedding=chunk.embedding,
            embedding_model=model,
            embedding_revision=revision,
            embedding_dimensions=dimensions,
        )
    )
    await db.commit()
    return document_id
