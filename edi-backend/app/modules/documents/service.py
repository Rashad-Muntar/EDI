from __future__ import annotations

import uuid
from collections.abc import AsyncIterable
from dataclasses import dataclass
from typing import BinaryIO

from sqlalchemy import ColumnElement, func, select, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import DependencyUnavailableError, NotFoundError
from app.core.logging import get_logger
from app.db.base import utcnow
from app.modules.audit.service import record_audit_event
from app.modules.auth.service import AuthContext
from app.modules.documents.models.document import Document, DocumentStatus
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


def _document_scope(
    actor: AuthContext, org_id: uuid.UUID, *, uploader_only: bool = False
) -> list[ColumnElement[bool]]:
    membership = actor.membership_for(org_id)
    if membership is None:
        raise NotFoundError("Organization not found.", code="ORG_NOT_FOUND")
    filters = [Document.organization_id == org_id]
    if uploader_only or membership.role != "org_admin":
        filters.append(Document.uploader_id == actor.user_id)
    return filters


async def list_documents(
    db: AsyncSession,
    *,
    actor: AuthContext,
    org_id: uuid.UUID,
    status: DocumentStatus | None,
    limit: int,
    offset: int,
) -> tuple[list[Document], int]:
    filters = _document_scope(actor, org_id)
    if status is None:
        filters.append(Document.status != DocumentStatus.DELETED)
    else:
        filters.append(Document.status == status)
    total = await db.scalar(select(func.count()).select_from(Document).where(*filters))
    documents = await db.scalars(
        select(Document)
        .where(*filters)
        .order_by(Document.created_at.desc(), Document.id.desc())
        .offset(offset)
        .limit(limit)
    )
    return list(documents), total or 0


async def get_document(
    db: AsyncSession, *, actor: AuthContext, org_id: uuid.UUID, document_id: uuid.UUID
) -> Document:
    document = await db.scalar(
        select(Document).where(Document.id == document_id, *_document_scope(actor, org_id))
    )
    if document is None:
        raise NotFoundError("Document not found.", code="DOCUMENT_NOT_FOUND")
    return document


@dataclass(frozen=True)
class DocumentDownload:
    file: BinaryIO
    filename: str
    content_type: str
    size_bytes: int


async def open_document_download(
    db: AsyncSession,
    *,
    actor: AuthContext,
    org_id: uuid.UUID,
    document_id: uuid.UUID,
    storage: OriginalFileStorage,
) -> DocumentDownload:
    # Hold the document lock until the original is open so deletion cannot win in between.
    document = await db.scalar(
        select(Document)
        .where(
            Document.id == document_id,
            Document.status != DocumentStatus.DELETED,
            *_document_scope(actor, org_id, uploader_only=True),
        )
        .with_for_update()
    )
    if document is None:
        raise NotFoundError("Document not found.", code="DOCUMENT_NOT_FOUND")
    if (
        document.storage_key is None
        or document.original_filename is None
        or document.content_type is None
        or document.size_bytes is None
    ):
        raise DependencyUnavailableError(
            "The original file is unavailable.", code="DOCUMENT_STORAGE_UNAVAILABLE"
        )
    try:
        file = await storage.open(document.storage_key)
    except OSError as exc:
        raise DependencyUnavailableError(
            "The original file is unavailable.", code="DOCUMENT_STORAGE_UNAVAILABLE"
        ) from exc
    download = DocumentDownload(
        file, document.original_filename, document.content_type, document.size_bytes
    )
    try:
        # Release the database connection before streaming the opened file.
        await db.rollback()
    except BaseException:
        file.close()
        raise
    return download


async def delete_document(
    db: AsyncSession,
    *,
    actor: AuthContext,
    org_id: uuid.UUID,
    document_id: uuid.UUID,
    storage: OriginalFileStorage,
) -> None:
    document = await db.scalar(
        select(Document)
        .where(Document.id == document_id, *_document_scope(actor, org_id))
        .with_for_update()
    )
    if document is None:
        raise NotFoundError("Document not found.", code="DOCUMENT_NOT_FOUND")

    key = document.storage_key
    if document.status != DocumentStatus.DELETED:
        document.status = DocumentStatus.DELETED
        document.deleted_at = utcnow()
        document.original_filename = None
        document.content_type = None
        document.size_bytes = None
        await record_audit_event(
            db,
            event_type="document.deleted",
            organization_id=org_id,
            actor_user_id=actor.user_id,
            target_type="document",
            target_id=str(document_id),
        )
        # Commit access revocation first. Keep the private key until storage confirms removal.
        await db.commit()
    else:
        await db.rollback()

    if key is None:
        return
    try:
        await storage.remove(key)
    except OSError as exc:
        logger.warning("document_deletion_cleanup_incomplete", document_id=str(document_id))
        raise DependencyUnavailableError(
            "Document access is revoked. Retry deletion to finish removing the original.",
            code="DOCUMENT_STORAGE_UNAVAILABLE",
        ) from exc

    await db.execute(
        update(Document)
        .where(
            Document.id == document_id,
            Document.organization_id == org_id,
            Document.status == DocumentStatus.DELETED,
            Document.storage_key == key,
        )
        .values(storage_key=None)
    )
    await db.commit()
