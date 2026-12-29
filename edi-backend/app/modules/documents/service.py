from __future__ import annotations

import uuid
from collections.abc import AsyncIterable

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import DependencyUnavailableError, NotFoundError
from app.core.logging import get_logger
from app.modules.auth.service import AuthContext
from app.modules.documents.models.document import Document
from app.modules.documents.models.validation import validate_document
from app.modules.documents.storage import OriginalFileStorage
from app.modules.organizations.models import Organization, OrganizationMembership

logger = get_logger(__name__)


async def upload_document(
    db: AsyncSession,
    *,
    actor: AuthContext,
    org_id: uuid.UUID,
    filename: str,
    content_type: str,
    chunks: AsyncIterable[bytes],
    max_bytes: int,
    storage: OriginalFileStorage,
) -> uuid.UUID:
    document_id = uuid.uuid4()
    storage_key = uuid.uuid4()
    # Authentication opened a transaction on this session. Release it during the upload.
    await db.rollback()
    try:
        size = await storage.save(
            storage_key,
            chunks,
            max_bytes=max_bytes,
            validate=lambda file: validate_document(file, content_type),
        )
    except OSError as exc:
        raise DependencyUnavailableError(
            "Original-file storage is unavailable.", code="DOCUMENT_STORAGE_UNAVAILABLE"
        ) from exc

    committing = False
    try:
        # Recheck membership after streaming, before attaching the original to the tenant.
        membership = await db.scalar(
            select(OrganizationMembership.id)
            .join(Organization, Organization.id == OrganizationMembership.organization_id)
            .where(
                Organization.id == org_id,
                Organization.is_active.is_(True),
                OrganizationMembership.user_id == actor.user_id,
                OrganizationMembership.is_active.is_(True),
            )
            .with_for_update()
        )
        if membership is None:
            raise NotFoundError("Organization not found.", code="ORG_NOT_FOUND")

        db.add(
            Document(
                id=document_id,
                organization_id=org_id,
                uploader_id=actor.user_id,
                original_filename=filename,
                content_type=content_type,
                size_bytes=size,
                storage_key=storage_key,
            )
        )
        await db.flush()
        committing = True
        await db.commit()
    except BaseException as exc:
        # A disconnected COMMIT can have succeeded on the server. Keep the private original
        # unless the database confirms that there is no document referring to it.
        try:
            await db.rollback()
            if not committing or await db.get(Document, document_id) is None:
                await storage.remove(storage_key)
        except (OSError, SQLAlchemyError):
            logger.warning("document_upload_cleanup_incomplete", document_id=str(document_id))
        if isinstance(exc, SQLAlchemyError):
            raise DependencyUnavailableError(
                "Document metadata could not be saved.", code="DOCUMENT_METADATA_UNAVAILABLE"
            ) from exc
        raise

    return document_id
