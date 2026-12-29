from __future__ import annotations

import uuid
from pathlib import Path
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, Request, status
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.requests import ClientDisconnect

from app.core.config import Settings, get_settings
from app.core.errors import AppError, DependencyUnavailableError, NotFoundError
from app.db.session import get_db
from app.modules.auth.deps import get_current_auth_context
from app.modules.auth.service import AuthContext
from app.modules.documents.models.validation import DOCX, PDF, upload_content_type
from app.modules.documents.service import upload_document
from app.modules.documents.storage import LocalOriginalFileStorage

router = APIRouter(prefix="/organizations/{org_id}/documents", tags=["Documents"])


class UploadResponse(BaseModel):
    id: uuid.UUID
    status: Literal["uploaded"] = "uploaded"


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
    if settings.storage_backend != "local":
        raise DependencyUnavailableError(
            "Original-file storage is unavailable.", code="DOCUMENT_STORAGE_UNAVAILABLE"
        )
    try:
        document_id = await upload_document(
            db,
            actor=actor,
            org_id=org_id,
            filename=filename,
            content_type=content_type,
            chunks=request.stream(),
            max_bytes=settings.max_upload_size_mb * 1024 * 1024,
            storage=LocalOriginalFileStorage(Path(settings.local_storage_path)),
        )
    except ClientDisconnect as exc:
        raise AppError(
            "The upload was interrupted.", code="DOCUMENT_UPLOAD_INTERRUPTED", status_code=400
        ) from exc
    return UploadResponse(id=document_id)
