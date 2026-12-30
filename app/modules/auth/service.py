from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import ColumnElement, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.config import Settings
from app.core.errors import ForbiddenError, NotFoundError, UnauthorizedError
from app.core.security import (
    create_access_token,
    generate_refresh_token,
    hash_refresh_token,
    verify_dummy_password,
    verify_password,
)
from app.db.base import utcnow
from app.modules.audit.service import record_audit_event
from app.modules.auth.models import AuthSession
from app.modules.auth.schemas import MembershipSummary, OrgRole, UserProfileResponse
from app.modules.organizations.models import Organization, OrganizationMembership
from app.modules.users.models import User


def ensure_utc(dt: datetime) -> datetime:
    """Normalize naive datetimes (e.g., from SQLite) to UTC-aware."""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def normalize_email(email: str) -> str:
    return email.strip().lower()


def active_membership(user_id: uuid.UUID, org_id: uuid.UUID) -> ColumnElement[bool]:
    return (
        select(OrganizationMembership.id)
        .join(Organization, Organization.id == OrganizationMembership.organization_id)
        .join(User, User.id == OrganizationMembership.user_id)
        .where(
            OrganizationMembership.organization_id == org_id,
            OrganizationMembership.user_id == user_id,
            OrganizationMembership.is_active.is_(True),
            Organization.is_active.is_(True),
            User.is_active.is_(True),
        )
        .exists()
    )


@dataclass(frozen=True)
class AuthContext:
    user_id: uuid.UUID
    email: str
    full_name: str
    is_super_admin: bool
    is_active: bool
    session_id: uuid.UUID
    active_organization_id: uuid.UUID | None
    active_organization_role: OrgRole | None
    memberships: tuple[MembershipSummary, ...]

    def to_profile_response(self) -> UserProfileResponse:
        return UserProfileResponse(
            id=self.user_id,
            email=self.email,
            full_name=self.full_name,
            is_super_admin=self.is_super_admin,
            is_active=self.is_active,
            active_organization_id=self.active_organization_id,
            active_organization_role=self.active_organization_role,
            memberships=list(self.memberships),
        )

    def membership_for(self, organization_id: uuid.UUID) -> MembershipSummary | None:
        for membership in self.memberships:
            if membership.organization_id == organization_id:
                return membership
        return None


@dataclass(frozen=True)
class IssuedTokens:
    access_token: str
    refresh_token: str
    expires_in: int
    context: AuthContext


async def _load_active_memberships(db: AsyncSession, user_id: uuid.UUID) -> list[MembershipSummary]:
    stmt = (
        select(OrganizationMembership)
        .options(selectinload(OrganizationMembership.organization))
        .join(Organization, Organization.id == OrganizationMembership.organization_id)
        .where(
            OrganizationMembership.user_id == user_id,
            OrganizationMembership.is_active.is_(True),
            Organization.is_active.is_(True),
        )
        .order_by(Organization.name.asc())
    )
    rows = (await db.execute(stmt)).scalars().all()
    summaries: list[MembershipSummary] = []
    for row in rows:
        role: OrgRole = "org_admin" if row.role == "org_admin" else "employee"
        summaries.append(
            MembershipSummary(
                organization_id=row.organization_id,
                organization_name=row.organization.name,
                organization_slug=row.organization.slug,
                role=role,
            )
        )
    return summaries


async def _resolve_active_org(
    db: AsyncSession,
    *,
    user: User,
    memberships: list[MembershipSummary],
    requested_org_id: uuid.UUID | None,
) -> tuple[uuid.UUID | None, OrgRole | None]:
    if requested_org_id is not None:
        for m in memberships:
            if m.organization_id == requested_org_id:
                return m.organization_id, m.role
        if user.is_super_admin:
            org = await db.get(Organization, requested_org_id)
            if org is None:
                raise NotFoundError("Organization not found.", code="ORG_NOT_FOUND")
            if not org.is_active:
                raise ForbiddenError("Organization is inactive.", code="ORG_INACTIVE")
            return org.id, None
        raise ForbiddenError(
            "You do not belong to the requested organization.",
            code="ORG_MEMBERSHIP_REQUIRED",
        )

    if memberships:
        return memberships[0].organization_id, memberships[0].role
    return None, None


async def build_auth_context(
    db: AsyncSession,
    *,
    user: User,
    session_id: uuid.UUID,
    active_org_id: uuid.UUID | None,
) -> AuthContext:
    memberships = await _load_active_memberships(db, user.id)
    active_role: OrgRole | None = None
    resolved_org_id: uuid.UUID | None = active_org_id

    if active_org_id is not None:
        matched = next((m for m in memberships if m.organization_id == active_org_id), None)
        if matched is not None:
            active_role = matched.role
        elif user.is_super_admin:
            org = await db.get(Organization, active_org_id)
            if org is None or not org.is_active:
                resolved_org_id = None
        else:
            resolved_org_id = None

    return AuthContext(
        user_id=user.id,
        email=user.email,
        full_name=user.full_name,
        is_super_admin=user.is_super_admin,
        is_active=user.is_active,
        session_id=session_id,
        active_organization_id=resolved_org_id,
        active_organization_role=active_role,
        memberships=tuple(memberships),
    )


def _issue_access_token(
    settings: Settings,
    *,
    user: User,
    session_id: uuid.UUID,
    active_org_id: uuid.UUID | None,
) -> str:
    return create_access_token(
        subject=str(user.id),
        session_id=str(session_id),
        active_org_id=str(active_org_id) if active_org_id else None,
        is_super_admin=user.is_super_admin,
        secret_key=settings.jwt_secret_key,
        ttl_minutes=settings.access_token_ttl_minutes,
        algorithm=settings.jwt_algorithm,
    )


async def authenticate_user(
    db: AsyncSession,
    settings: Settings,
    *,
    email: str,
    password: str,
    organization_id: uuid.UUID | None = None,
    user_agent: str | None = None,
    ip_address: str | None = None,
) -> IssuedTokens:
    """Validate credentials and create a server-side session (FR-001, UC-001)."""
    normalized = normalize_email(email)
    user = (
        await db.execute(select(User).where(User.email == normalized))
    ).scalar_one_or_none()

    if user is None:
        verify_dummy_password(password)
        await record_audit_event(
            db,
            event_type="auth.login.failed",
            metadata={"reason": "invalid_credentials"},
        )
        await db.commit()
        raise UnauthorizedError("Invalid email or password.", code="AUTH_INVALID_CREDENTIALS")

    if not verify_password(password, user.password_hash):
        await record_audit_event(
            db,
            event_type="auth.login.failed",
            actor_user_id=user.id,
            metadata={"reason": "invalid_credentials"},
        )
        await db.commit()
        raise UnauthorizedError("Invalid email or password.", code="AUTH_INVALID_CREDENTIALS")

    if not user.is_active:
        await record_audit_event(
            db,
            event_type="auth.login.failed",
            actor_user_id=user.id,
            metadata={"reason": "inactive_user"},
        )
        await db.commit()
        raise UnauthorizedError("Invalid email or password.", code="AUTH_INVALID_CREDENTIALS")

    memberships = await _load_active_memberships(db, user.id)
    if not user.is_super_admin and not memberships:
        await record_audit_event(
            db,
            event_type="auth.login.failed",
            actor_user_id=user.id,
            metadata={"reason": "no_active_membership"},
        )
        await db.commit()
        raise UnauthorizedError("Invalid email or password.", code="AUTH_INVALID_CREDENTIALS")

    active_org_id, _ = await _resolve_active_org(
        db,
        user=user,
        memberships=memberships,
        requested_org_id=organization_id,
    )

    now = utcnow()
    raw_refresh, refresh_hash = generate_refresh_token()
    session = AuthSession(
        user_id=user.id,
        active_organization_id=active_org_id,
        refresh_token_hash=refresh_hash,
        user_agent=user_agent[:512] if user_agent else None,
        ip_address=ip_address[:64] if ip_address else None,
        expires_at=now + timedelta(days=settings.refresh_token_ttl_days),
        created_at=now,
        last_used_at=now,
    )
    user.last_login_at = now
    db.add(session)
    await db.flush()

    await record_audit_event(
        db,
        event_type="auth.login.succeeded",
        organization_id=active_org_id,
        actor_user_id=user.id,
        target_type="auth_session",
        target_id=str(session.id),
    )
    await db.commit()

    context = await build_auth_context(
        db, user=user, session_id=session.id, active_org_id=active_org_id
    )
    access_token = _issue_access_token(
        settings, user=user, session_id=session.id, active_org_id=active_org_id
    )
    return IssuedTokens(
        access_token=access_token,
        refresh_token=raw_refresh,
        expires_in=settings.access_token_ttl_minutes * 60,
        context=context,
    )


async def refresh_auth_session(
    db: AsyncSession,
    settings: Settings,
    *,
    raw_refresh_token: str,
) -> IssuedTokens:
    """Validate and rotate an opaque refresh token backed by auth_sessions (FR-002)."""
    digest = hash_refresh_token(raw_refresh_token)
    session = (
        await db.execute(
            select(AuthSession)
            .options(selectinload(AuthSession.user))
            .where(AuthSession.refresh_token_hash == digest)
        )
    ).scalar_one_or_none()

    now = utcnow()
    if (
        session is None
        or session.revoked_at is not None
        or ensure_utc(session.expires_at) <= now
        or not session.user.is_active
    ):
        await record_audit_event(
            db,
            event_type="auth.refresh.failed",
            actor_user_id=session.user_id if session else None,
            metadata={"reason": "invalid_or_revoked_session"},
        )
        await db.commit()
        raise UnauthorizedError("Invalid or expired refresh token.", code="AUTH_INVALID_REFRESH")

    user = session.user
    memberships = await _load_active_memberships(db, user.id)
    if not user.is_super_admin and not memberships:
        session.revoked_at = now
        await db.commit()
        raise UnauthorizedError("No active organization membership.", code="AUTH_INVALID_REFRESH")

    active_org_id = session.active_organization_id
    if (
        active_org_id is not None
        and not user.is_super_admin
        and not any(m.organization_id == active_org_id for m in memberships)
    ):
        active_org_id = memberships[0].organization_id
        session.active_organization_id = active_org_id

    new_raw_refresh, new_refresh_hash = generate_refresh_token()
    session.refresh_token_hash = new_refresh_hash
    session.last_used_at = now
    session.expires_at = now + timedelta(days=settings.refresh_token_ttl_days)
    await db.commit()

    context = await build_auth_context(
        db, user=user, session_id=session.id, active_org_id=active_org_id
    )
    access_token = _issue_access_token(
        settings, user=user, session_id=session.id, active_org_id=active_org_id
    )
    return IssuedTokens(
        access_token=access_token,
        refresh_token=new_raw_refresh,
        expires_in=settings.access_token_ttl_minutes * 60,
        context=context,
    )


async def revoke_session(
    db: AsyncSession,
    *,
    session_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    organization_id: uuid.UUID | None,
) -> None:
    """Immediately revoke a server-side session on logout (FR-002)."""
    session = await db.get(AuthSession, session_id)
    if session is not None and session.revoked_at is None:
        session.revoked_at = utcnow()
    await record_audit_event(
        db,
        event_type="auth.logout",
        organization_id=organization_id,
        actor_user_id=actor_user_id,
        target_type="auth_session",
        target_id=str(session_id),
    )
    await db.commit()


async def switch_active_organization(
    db: AsyncSession,
    settings: Settings,
    *,
    context: AuthContext,
    organization_id: uuid.UUID,
) -> IssuedTokens:
    """Switch the active organization on an existing session after verifying authorization."""
    user = await db.get(User, context.user_id)
    session = await db.get(AuthSession, context.session_id)
    if user is None or session is None or session.revoked_at is not None or not user.is_active:
        raise UnauthorizedError("Session is no longer active.", code="AUTH_SESSION_REVOKED")

    memberships = await _load_active_memberships(db, user.id)
    new_org_id, _ = await _resolve_active_org(
        db,
        user=user,
        memberships=memberships,
        requested_org_id=organization_id,
    )

    new_raw_refresh, new_refresh_hash = generate_refresh_token()
    session.active_organization_id = new_org_id
    session.refresh_token_hash = new_refresh_hash
    session.last_used_at = utcnow()

    await record_audit_event(
        db,
        event_type="auth.organization_switched",
        organization_id=new_org_id,
        actor_user_id=user.id,
        target_type="auth_session",
        target_id=str(session.id),
    )
    await db.commit()

    updated_context = await build_auth_context(
        db, user=user, session_id=session.id, active_org_id=new_org_id
    )
    access_token = _issue_access_token(
        settings, user=user, session_id=session.id, active_org_id=new_org_id
    )
    return IssuedTokens(
        access_token=access_token,
        refresh_token=new_raw_refresh,
        expires_in=settings.access_token_ttl_minutes * 60,
        context=updated_context,
    )
