from __future__ import annotations

import uuid

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.errors import ConflictError, NotFoundError, ValidationError
from app.core.security import hash_password
from app.db.base import utcnow
from app.modules.audit.service import record_audit_event
from app.modules.auth.models import AuthSession
from app.modules.auth.service import AuthContext, normalize_email
from app.modules.organizations.models import Organization, OrganizationMembership
from app.modules.users.models import User
from app.modules.users.schemas import (
    OrgRole,
    OrgUserCreateRequest,
    OrgUserResponse,
    OrgUserUpdateRequest,
)


def _to_org_user_response(m: OrganizationMembership) -> OrgUserResponse:
    role: OrgRole = "org_admin" if m.role == "org_admin" else "employee"
    return OrgUserResponse(
        user_id=m.user_id,
        organization_id=m.organization_id,
        email=m.user.email,
        full_name=m.user.full_name,
        role=role,
        membership_active=m.is_active,
        user_active=m.user.is_active,
        last_login_at=m.user.last_login_at,
        created_at=m.created_at,
    )


async def _ensure_org_exists(db: AsyncSession, org_id: uuid.UUID) -> Organization:
    org = await db.get(Organization, org_id)
    if org is None:
        raise NotFoundError("Organization not found.", code="ORG_NOT_FOUND")
    return org


async def _count_other_active_admins(
    db: AsyncSession,
    *,
    org_id: uuid.UUID,
    exclude_user_id: uuid.UUID,
) -> int:
    stmt = (
        select(func.count())
        .select_from(OrganizationMembership)
        .where(
            OrganizationMembership.organization_id == org_id,
            OrganizationMembership.role == "org_admin",
            OrganizationMembership.is_active.is_(True),
            OrganizationMembership.user_id != exclude_user_id,
        )
    )
    return int((await db.execute(stmt)).scalar_one())


async def list_org_users(
    db: AsyncSession,
    *,
    org_id: uuid.UUID,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[OrgUserResponse], int]:
    await _ensure_org_exists(db, org_id)
    total = int(
        (
            await db.execute(
                select(func.count())
                .select_from(OrganizationMembership)
                .where(OrganizationMembership.organization_id == org_id)
            )
        ).scalar_one()
    )
    rows = (
        await db.execute(
            select(OrganizationMembership)
            .options(selectinload(OrganizationMembership.user))
            .where(OrganizationMembership.organization_id == org_id)
            .order_by(OrganizationMembership.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
    ).scalars().all()
    return [_to_org_user_response(row) for row in rows], total


async def create_org_user(
    db: AsyncSession,
    *,
    org_id: uuid.UUID,
    payload: OrgUserCreateRequest,
    actor: AuthContext,
) -> OrgUserResponse:
    """Create a user & membership in org_id (FR-005).

    Org Admins cannot attach or enumerate existing users from other organizations.
    Platform Super Admins may attach an existing user without supplying a new password.
    """
    await _ensure_org_exists(db, org_id)
    normalized = normalize_email(str(payload.email))
    existing_user = (
        await db.execute(select(User).where(User.email == normalized))
    ).scalar_one_or_none()

    if existing_user is not None:
        if not actor.is_super_admin:
            raise ConflictError(
                "Unable to create user with the provided email.",
                code="USER_EMAIL_CONFLICT",
            )
        existing_membership = (
            await db.execute(
                select(OrganizationMembership).where(
                    OrganizationMembership.organization_id == org_id,
                    OrganizationMembership.user_id == existing_user.id,
                )
            )
        ).scalar_one_or_none()
        if existing_membership is not None:
            raise ConflictError(
                "User is already a member of this organization.",
                code="MEMBERSHIP_EXISTS",
            )
        user = existing_user
    else:
        if not payload.password:
            raise ValidationError(
                "Password is required when creating a new user.",
                code="PASSWORD_REQUIRED",
            )
        user = User(
            email=normalized,
            full_name=payload.full_name.strip(),
            password_hash=hash_password(payload.password),
            is_active=True,
        )
        db.add(user)
        await db.flush()

    membership = OrganizationMembership(
        organization_id=org_id,
        user_id=user.id,
        role=payload.role,
        is_active=True,
    )
    db.add(membership)
    await db.flush()

    await record_audit_event(
        db,
        event_type="user.created" if existing_user is None else "user.added_to_org",
        organization_id=org_id,
        actor_user_id=actor.user_id,
        target_type="user",
        target_id=str(user.id),
        metadata={"role": payload.role},
    )
    await db.commit()

    loaded = (
        await db.execute(
            select(OrganizationMembership)
            .options(selectinload(OrganizationMembership.user))
            .where(OrganizationMembership.id == membership.id)
        )
    ).scalar_one()
    return _to_org_user_response(loaded)


async def update_org_user(
    db: AsyncSession,
    *,
    org_id: uuid.UUID,
    user_id: uuid.UUID,
    payload: OrgUserUpdateRequest,
    actor: AuthContext,
) -> OrgUserResponse:
    """Update a user's membership role, active status, or name within org_id."""
    membership = (
        await db.execute(
            select(OrganizationMembership)
            .options(selectinload(OrganizationMembership.user))
            .where(
                OrganizationMembership.organization_id == org_id,
                OrganizationMembership.user_id == user_id,
            )
        )
    ).scalar_one_or_none()
    if membership is None:
        raise NotFoundError("User not found in this organization.", code="USER_NOT_FOUND")

    demoting_admin = (
        membership.role == "org_admin"
        and membership.is_active
        and (payload.role == "employee" or payload.is_active is False)
    )
    if demoting_admin and not actor.is_super_admin:
        remaining = await _count_other_active_admins(db, org_id=org_id, exclude_user_id=user_id)
        if remaining == 0:
            raise ConflictError(
                "Cannot remove or demote the last active Organization Admin.",
                code="LAST_ORG_ADMIN",
            )

    event_type = "user.updated"
    changes: dict[str, object] = {}
    if payload.full_name is not None:
        membership.user.full_name = payload.full_name.strip()
        changes["full_name"] = membership.user.full_name
    if payload.role is not None and payload.role != membership.role:
        membership.role = payload.role
        changes["role"] = payload.role
        event_type = "user.role_changed"
    if payload.is_active is not None and payload.is_active != membership.is_active:
        membership.is_active = payload.is_active
        changes["membership_active"] = payload.is_active
        if not payload.is_active:
            event_type = "user.deactivated"
            await _revoke_user_org_sessions(db, user_id=user_id, org_id=org_id)

    await record_audit_event(
        db,
        event_type=event_type,
        organization_id=org_id,
        actor_user_id=actor.user_id,
        target_type="user",
        target_id=str(user_id),
        metadata={"changes": changes},
    )
    await db.commit()
    await db.refresh(membership)
    return _to_org_user_response(membership)


async def _revoke_user_org_sessions(
    db: AsyncSession,
    *,
    user_id: uuid.UUID,
    org_id: uuid.UUID,
) -> None:
    await db.execute(
        update(AuthSession)
        .where(
            AuthSession.user_id == user_id,
            AuthSession.active_organization_id == org_id,
            AuthSession.revoked_at.is_(None),
        )
        .values(revoked_at=utcnow())
    )


async def deactivate_org_user(
    db: AsyncSession,
    *,
    org_id: uuid.UUID,
    user_id: uuid.UUID,
    actor: AuthContext,
) -> OrgUserResponse:
    """Deactivate a user's membership in org_id and revoke active sessions for org_id."""
    return await update_org_user(
        db,
        org_id=org_id,
        user_id=user_id,
        payload=OrgUserUpdateRequest(is_active=False),
        actor=actor,
    )
