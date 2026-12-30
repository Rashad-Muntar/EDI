from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import correlation_id_ctx, redact_sensitive_processor
from app.modules.audit.models import AuditEvent


def _sanitize_metadata(metadata: dict[str, Any] | None) -> dict[str, Any]:
    if not metadata:
        return {}
    return redact_sensitive_processor(None, "info", dict(metadata))


async def record_audit_event(
    db: AsyncSession,
    *,
    event_type: str,
    organization_id: uuid.UUID | None = None,
    actor_user_id: uuid.UUID | None = None,
    target_type: str | None = None,
    target_id: str | None = None,
    metadata: dict[str, Any] | None = None,
    correlation_id: str | None = None,
) -> AuditEvent:
    """Persist a sanitized security/administrative audit event (FR-008, NFR-SEC-014)."""
    event = AuditEvent(
        organization_id=organization_id,
        actor_user_id=actor_user_id,
        event_type=event_type,
        target_type=target_type,
        target_id=target_id,
        correlation_id=correlation_id or correlation_id_ctx.get(),
        event_metadata=_sanitize_metadata(metadata),
    )
    db.add(event)
    return event
