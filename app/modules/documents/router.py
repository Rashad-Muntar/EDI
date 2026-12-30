from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from datetime import datetime
from pathlib import Path
from typing import Annotated, BinaryIO, Literal
from urllib.parse import quote

from fastapi import APIRouter, Depends, Query, Request, Response, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool
from starlette.requests import ClientDisconnect

from app.core.config import Settings, get_settings
from app.core.errors import AppError, DependencyUnavailableError, NotFoundError
from app.db.session import get_db
from app.modules.auth.deps import get_current_auth_context
from app.modules.auth.service import AuthContext
from app.modules.documents.models.document import DocumentStatus
from app.modules.documents.models.validation import DOCX, PDF, upload_content_type
from app.modules.documents.service import (
    change_document_grant,
    delete_document,
    get_document,
    list_document_grants,
    list_documents,
    open_document_download,
    upload_document,
)
from app.modules.documents.storage import LocalOriginalFileStorage

router = APIRouter(prefix="/organizations/{org_id}/documents", tags=["Documents"])


class UploadResponse(BaseModel):
    id: uuid.UUID
    status: Literal["uploaded"] = "uploaded"


class DocumentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    uploader_id: uuid.UUID
    original_filename: str | None
    content_type: str | None
    size_bytes: int | None
    status: DocumentStatus
    created_at: datetime
    deleted_at: datetime | None


class DocumentListResponse(BaseModel):
    items: list[DocumentResponse]
    total: int
    limit: int
    offset: int


class DocumentGrantListResponse(BaseModel):
    user_ids: list[uuid.UUID]
    total: int
    limit: int
    offset: int


def _original_storage(settings: Settings) -> LocalOriginalFileStorage:
    if settings.storage_backend != "local":
        raise DependencyUnavailableError(
            "Original-file storage is unavailable.", code="DOCUMENT_STORAGE_UNAVAILABLE"
        )
    return LocalOriginalFileStorage(Path(settings.local_storage_path))


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    response_model=UploadResponse,
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {
                media_type: {"schema": {"type": "string", "format": "binary"}}
                for media_type in (PDF, DOCX)
            },
        }
    },
)
async def create_document(
    org_id: uuid.UUID,
    request: Request,
    filename: Annotated[str, Query(min_length=1, max_length=255)],
    actor: AuthContext = Depends(get_current_auth_context),
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> UploadResponse:
    if actor.membership_for(org_id) is None:
        raise NotFoundError("Organization not found.", code="ORG_NOT_FOUND")
    content_type = upload_content_type(filename, request.headers.get("content-type", ""))
    try:
        document_id = await upload_document(
            db,
            actor=actor,
            org_id=org_id,
            filename=filename,
            content_type=content_type,
            chunks=request.stream(),
            max_bytes=settings.max_upload_size_mb * 1024 * 1024,
            storage=_original_storage(settings),
        )
    except ClientDisconnect as exc:
        raise AppError(
            "The upload was interrupted.", code="DOCUMENT_UPLOAD_INTERRUPTED", status_code=400
        ) from exc
    return UploadResponse(id=document_id)


@router.get("", response_model=DocumentListResponse, response_model_exclude_none=True)
async def library(
    org_id: uuid.UUID,
    response: Response,
    document_status: DocumentStatus | None = Query(default=None, alias="status"),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    actor: AuthContext = Depends(get_current_auth_context),
    db: AsyncSession = Depends(get_db),
) -> DocumentListResponse:
    documents, total = await list_documents(
        db, actor=actor, org_id=org_id, status=document_status, limit=limit, offset=offset
    )
    response.headers["Cache-Control"] = "private, no-store"
    return DocumentListResponse(
        items=[DocumentResponse.model_validate(document) for document in documents],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/{document_id}", response_model=DocumentResponse, response_model_exclude_none=True)
async def document_metadata(
    org_id: uuid.UUID,
    document_id: uuid.UUID,
    response: Response,
    actor: AuthContext = Depends(get_current_auth_context),
    db: AsyncSession = Depends(get_db),
) -> DocumentResponse:
    document = await get_document(db, actor=actor, org_id=org_id, document_id=document_id)
    response.headers["Cache-Control"] = "private, no-store"
    return DocumentResponse.model_validate(document)


async def _download_chunks(file: BinaryIO) -> AsyncIterator[bytes]:
    try:
        while chunk := await run_in_threadpool(file.read, 64 * 1024):
            yield chunk
    finally:
        file.close()


@router.get("/{document_id}/download", response_class=StreamingResponse)
async def download_document(
    org_id: uuid.UUID,
    document_id: uuid.UUID,
    actor: AuthContext = Depends(get_current_auth_context),
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> StreamingResponse:
    download = await open_document_download(
        db, actor=actor, org_id=org_id, document_id=document_id, storage=_original_storage(settings)
    )
    filename = quote(download.filename, safe="")
    return StreamingResponse(
        _download_chunks(download.file),
        media_type=download.content_type,
        headers={
            "Cache-Control": "private, no-store",
            "Content-Disposition": f"attachment; filename*=UTF-8''{filename}",
            "Content-Length": str(download.size_bytes),
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.delete("/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_document(
    org_id: uuid.UUID,
    document_id: uuid.UUID,
    actor: AuthContext = Depends(get_current_auth_context),
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> Response:
    await delete_document(
        db, actor=actor, org_id=org_id, document_id=document_id, storage=_original_storage(settings)
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/{document_id}/permissions", response_model=DocumentGrantListResponse)
async def document_permissions(
    org_id: uuid.UUID,
    document_id: uuid.UUID,
    response: Response,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    actor: AuthContext = Depends(get_current_auth_context),
    db: AsyncSession = Depends(get_db),
) -> DocumentGrantListResponse:
    users, total = await list_document_grants(
        db, actor=actor, org_id=org_id, document_id=document_id, limit=limit, offset=offset
    )
    response.headers["Cache-Control"] = "private, no-store"
    return DocumentGrantListResponse(user_ids=users, total=total, limit=limit, offset=offset)


@router.put("/{document_id}/permissions/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
async def grant_document_access(
    org_id: uuid.UUID,
    document_id: uuid.UUID,
    user_id: uuid.UUID,
    actor: AuthContext = Depends(get_current_auth_context),
    db: AsyncSession = Depends(get_db),
) -> Response:
    await change_document_grant(
        db, actor=actor, org_id=org_id, document_id=document_id, user_id=user_id, grant_access=True
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.delete("/{document_id}/permissions/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
async def revoke_document_access(
    org_id: uuid.UUID,
    document_id: uuid.UUID,
    user_id: uuid.UUID,
    actor: AuthContext = Depends(get_current_auth_context),
    db: AsyncSession = Depends(get_db),
) -> Response:
    await change_document_grant(
        db, actor=actor, org_id=org_id, document_id=document_id, user_id=user_id, grant_access=False
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)
