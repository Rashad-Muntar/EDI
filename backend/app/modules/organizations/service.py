from __future__ import annotations

import uuid

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import ConflictError, NotFoundError
from app.core.security import hash_password
from app.db.base import utcnow
from app.modules.audit.models import AuditEvent
from app.modules.audit.service import record_audit_event
from app.modules.auth.models import AuthSession
from app.modules.auth.service import AuthContext, normalize_email
from app.modules.organizations.models import Organization, OrganizationMembership
from app.modules.organizations.schemas import (
    OrganizationCreateRequest,
    OrganizationUpdateRequest,
)
from app.modules.users.models import User


async def list_organizations(
    db: AsyncSession,
    *,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[Organization], int]:
    total = int(
        (await db.execute(select(func.count()).select_from(Organization))).scalar_one()
    )
    rows = (
        await db.execute(
            select(Organization).order_by(Organization.name.asc()).limit(limit).offset(offset)
        )
    ).scalars().all()
    return list(rows), total


async def get_organization_by_id(db: AsyncSession, org_id: uuid.UUID) -> Organization:
    org = await db.get(Organization, org_id)
    if org is None:
        raise NotFoundError("Organization not found.", code="ORG_NOT_FOUND")
    return org


async def create_organization(
    db: AsyncSession,
    *,
    payload: OrganizationCreateRequest,
    actor: AuthContext,
) -> Organization:
    """Create an organization and optional initial Org Admin atomically (NFR-REL-005)."""
    existing_slug = (
        await db.execute(select(Organization).where(Organization.slug == payload.slug))
    ).scalar_one_or_none()
    if existing_slug is not None:
        raise ConflictError("Organization slug already exists.", code="ORG_SLUG_CONFLICT")

    org = Organization(name=payload.name.strip(), slug=payload.slug, is_active=True)
    db.add(org)
    await db.flush()

    initial_admin_id: str | None = None
    if payload.initial_admin is not None:
        admin_email = normalize_email(str(payload.initial_admin.email))
        existing_user = (
            await db.execute(select(User).where(User.email == admin_email))
        ).scalar_one_or_none()
        if existing_user is not None:
            raise ConflictError(
                "A user with the initial admin email already exists.",
                code="USER_EMAIL_CONFLICT",
            )
        admin_user = User(
            email=admin_email,
            full_name=payload.initial_admin.full_name.strip(),
            password_hash=hash_password(payload.initial_admin.password),
            is_active=True,
        )
        db.add(admin_user)
        await db.flush()
        db.add(
            OrganizationMembership(
                organization_id=org.id,
                user_id=admin_user.id,
                role="org_admin",
                is_active=True,
            )
        )
        initial_admin_id = str(admin_user.id)

    await record_audit_event(
        db,
        event_type="org.created",
        organization_id=org.id,
        actor_user_id=actor.user_id,
        target_type="organization",
        target_id=str(org.id),
        metadata={"slug": org.slug, "initial_admin_user_id": initial_admin_id},
    )
    await db.commit()
    await db.refresh(org)
    return org


async def update_organization(
    db: AsyncSession,
    *,
    org_id: uuid.UUID,
    payload: OrganizationUpdateRequest,
    actor: AuthContext,
) -> Organization:
    org = await get_organization_by_id(db, org_id)
    changes: dict[str, object] = {}

    if payload.slug is not None and payload.slug != org.slug:
        conflict = (
            await db.execute(select(Organization).where(Organization.slug == payload.slug))
        ).scalar_one_or_none()
        if conflict is not None:
            raise ConflictError("Organization slug already exists.", code="ORG_SLUG_CONFLICT")
        org.slug = payload.slug
        changes["slug"] = payload.slug

    if payload.name is not None:
        org.name = payload.name.strip()
        changes["name"] = org.name

    event_type = "org.updated"
    if payload.is_active is not None and payload.is_active != org.is_active:
        org.is_active = payload.is_active
        changes["is_active"] = payload.is_active
        if not payload.is_active:
            event_type = "org.deactivated"
            # Revoke active sessions scoped to the deactivated organization immediately.
            await db.execute(
                update(AuthSession)
                .where(
                    AuthSession.active_organization_id == org.id,
                    AuthSession.revoked_at.is_(None),
                )
                .values(revoked_at=utcnow())
            )

    await record_audit_event(
        db,
        event_type=event_type,
        organization_id=org.id,
        actor_user_id=actor.user_id,
        target_type="organization",
        target_id=str(org.id),
        metadata={"changes": changes},
    )
    await db.commit()
    await db.refresh(org)
    return org


async def list_org_audit_events(
    db: AsyncSession,
    *,
    org_id: uuid.UUID,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[AuditEvent], int]:
    await get_organization_by_id(db, org_id)
    total = int(
        (
            await db.execute(
                select(func.count())
                .select_from(AuditEvent)
                .where(AuditEvent.organization_id == org_id)
            )
        ).scalar_one()
    )
    rows = (
        await db.execute(
            select(AuditEvent)
            .where(AuditEvent.organization_id == org_id)
            .order_by(AuditEvent.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
    ).scalars().all()
    return list(rows), total
