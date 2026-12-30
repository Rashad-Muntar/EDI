from __future__ import annotations

import secrets
import uuid
from datetime import datetime, timedelta
from hashlib import sha256

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload
from starlette.concurrency import run_in_threadpool

from app.core.config import Settings
from app.core.errors import (
    ConflictError,
    DependencyUnavailableError,
    ForbiddenError,
    NotFoundError,
    UnauthorizedError,
    ValidationError,
)
from app.core.security import hash_password, verify_password
from app.db.base import utcnow
from app.modules.audit.service import record_audit_event
from app.modules.auth.models import AuthSession
from app.modules.auth.service import AuthContext, ensure_utc, normalize_email
from app.modules.organizations.models import Organization, OrganizationMembership
from app.modules.users.invitation_email import send_invitation_email
from app.modules.users.models import OrganizationInvitation, User
from app.modules.users.schemas import (
    InvitationStatus,
    OrgInvitationAcceptRequest,
    OrgInvitationCreatedResponse,
    OrgInvitationCreateRequest,
    OrgInvitationListResponse,
    OrgInvitationPreviewResponse,
    OrgInvitationResponse,
    OrgInvitationTokenRequest,
    OrgRole,
    OrgUserCreateRequest,
    OrgUserResponse,
    OrgUserUpdateRequest,
)

INVITATION_TERMS = (
    "Use EDI only to access organization resources you are authorized to use. "
    "Do not share your account or organization information with unauthorized people."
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


def _invitation_response(
    invitation: OrganizationInvitation, now: datetime
) -> OrgInvitationResponse:
    state: InvitationStatus = "pending"
    if invitation.accepted_at is not None:
        state = "accepted"
    elif invitation.rejected_at is not None:
        state = "rejected"
    elif invitation.revoked_at is not None:
        state = "revoked"
    elif ensure_utc(invitation.expires_at) <= now:
        state = "expired"

    return OrgInvitationResponse(
        id=invitation.id,
        organization_id=invitation.organization_id,
        email=invitation.email,
        role="org_admin" if invitation.role == "org_admin" else "employee",
        status=state,
        created_at=ensure_utc(invitation.created_at),
        expires_at=ensure_utc(invitation.expires_at),
    )


async def _lock_invitation_organization(db: AsyncSession, org_id: uuid.UUID) -> bool:
    # Serialize issuance and acceptance within a tenant, including organization deactivation.
    active = await db.scalar(
        select(Organization.is_active).where(Organization.id == org_id).with_for_update()
    )
    return active is True


async def _org_membership_exists(
    db: AsyncSession, org_id: uuid.UUID, user_id: uuid.UUID
) -> bool:
    return await db.scalar(
        select(OrganizationMembership.id).where(
            OrganizationMembership.organization_id == org_id,
            OrganizationMembership.user_id == user_id,
        )
    ) is not None


async def create_org_invitation(
    db: AsyncSession,
    *,
    org_id: uuid.UUID,
    payload: OrgInvitationCreateRequest,
    actor: AuthContext,
    settings: Settings,
) -> OrgInvitationCreatedResponse:
    if not await _lock_invitation_organization(db, org_id):
        raise NotFoundError("Active organization not found.", code="ORG_NOT_FOUND")

    email = normalize_email(str(payload.email))
    member = await db.scalar(
        select(OrganizationMembership.id)
        .join(User, OrganizationMembership.user_id == User.id)
        .where(OrganizationMembership.organization_id == org_id, User.email == email)
    )
    if member is not None:
        raise ConflictError("User already belongs to the organization.", code="MEMBERSHIP_EXISTS")

    now = utcnow()
    pending = await db.scalar(
        select(OrganizationInvitation.id)
        .where(
            OrganizationInvitation.organization_id == org_id,
            OrganizationInvitation.email == email,
            OrganizationInvitation.expires_at > now,
            OrganizationInvitation.accepted_at.is_(None),
            OrganizationInvitation.revoked_at.is_(None),
            OrganizationInvitation.rejected_at.is_(None),
        )
        .limit(1)
    )
    if pending is not None:
        raise ConflictError("A pending invitation already exists.", code="INVITATION_EXISTS")

    token = secrets.token_urlsafe(48)
    invitation = OrganizationInvitation(
        organization_id=org_id,
        email=email,
        role=payload.role,
        token_hash=sha256(token.encode()).hexdigest(),
        expires_at=now + timedelta(days=7),
    )
    db.add(invitation)
    await db.flush()
    await record_audit_event(
        db,
        event_type="user.invitation_created",
        organization_id=org_id,
        actor_user_id=actor.user_id,
        target_type="organization_invitation",
        target_id=str(invitation.id),
        metadata={"role": invitation.role},
    )
    organization = await _ensure_org_exists(db, org_id)
    try:
        await run_in_threadpool(
            send_invitation_email,
            settings,
            email=email,
            organization=organization.name,
            org_id=str(org_id),
            role=invitation.role,
            token=token,
        )
    except OSError as exc:
        await db.rollback()
        raise DependencyUnavailableError(
            "The invitation email could not be sent. Try again later.",
            code="INVITATION_EMAIL_UNAVAILABLE",
        ) from exc
    await db.commit()
    return OrgInvitationCreatedResponse(
        **_invitation_response(invitation, now).model_dump(), token=token
    )


async def list_org_invitations(
    db: AsyncSession, *, org_id: uuid.UUID, limit: int, offset: int
) -> OrgInvitationListResponse:
    await _ensure_org_exists(db, org_id)
    query = select(OrganizationInvitation).where(OrganizationInvitation.organization_id == org_id)
    total = await db.scalar(select(func.count()).select_from(query.subquery()))
    invitations = await db.scalars(
        query.order_by(OrganizationInvitation.created_at.desc(), OrganizationInvitation.id)
        .limit(limit)
        .offset(offset)
    )
    now = utcnow()
    return OrgInvitationListResponse(
        items=[_invitation_response(invitation, now) for invitation in invitations],
        total=total or 0,
        limit=limit,
        offset=offset,
    )


async def revoke_org_invitation(
    db: AsyncSession, *, org_id: uuid.UUID, invitation_id: uuid.UUID, actor: AuthContext
) -> None:
    invitation = await db.scalar(
        select(OrganizationInvitation)
        .where(
            OrganizationInvitation.organization_id == org_id,
            OrganizationInvitation.id == invitation_id,
        )
        .with_for_update()
    )
    if invitation is None:
        raise NotFoundError("Invitation not found.", code="INVITATION_NOT_FOUND")
    now = utcnow()
    state = _invitation_response(invitation, now).status
    if state == "revoked":
        return
    if state != "pending":
        raise ConflictError("Invitation is no longer pending.", code="INVITATION_CLOSED")

    invitation.revoked_at = now
    await record_audit_event(
        db,
        event_type="user.invitation_revoked",
        organization_id=org_id,
        actor_user_id=actor.user_id,
        target_type="organization_invitation",
        target_id=str(invitation.id),
    )
    await db.commit()


async def _pending_invitation(
    db: AsyncSession, org_id: uuid.UUID, payload: OrgInvitationTokenRequest, *, lock: bool
) -> OrganizationInvitation:
    unavailable = NotFoundError(
        "Invitation is invalid or no longer available.", code="INVITATION_NOT_FOUND"
    )
    token_hash = sha256(payload.token.get_secret_value().encode()).hexdigest()
    invitation_query = select(OrganizationInvitation).where(
        OrganizationInvitation.organization_id == org_id,
        OrganizationInvitation.token_hash == token_hash,
        OrganizationInvitation.accepted_at.is_(None),
        OrganizationInvitation.revoked_at.is_(None),
        OrganizationInvitation.rejected_at.is_(None),
    )
    if lock:
        # Invalid tokens must not take the tenant lock.
        invitation_id = await db.scalar(
            invitation_query.with_only_columns(OrganizationInvitation.id)
        )
        if invitation_id is None or not await _lock_invitation_organization(db, org_id):
            raise unavailable
        invitation_query = invitation_query.with_for_update()
    else:
        invitation_query = invitation_query.join(Organization).where(
            Organization.is_active.is_(True)
        )
    invitation = await db.scalar(invitation_query)
    if invitation is None or ensure_utc(invitation.expires_at) <= utcnow():
        raise unavailable
    return invitation


async def preview_org_invitation(
    db: AsyncSession, *, org_id: uuid.UUID, payload: OrgInvitationTokenRequest
) -> OrgInvitationPreviewResponse:
    invitation = await _pending_invitation(db, org_id, payload, lock=False)
    organization = await _ensure_org_exists(db, org_id)
    user_id = await db.scalar(select(User.id).where(User.email == invitation.email))
    return OrgInvitationPreviewResponse(
        organization_name=organization.name,
        role="org_admin" if invitation.role == "org_admin" else "employee",
        existing_account=user_id is not None,
        terms=INVITATION_TERMS,
    )


async def reject_org_invitation(
    db: AsyncSession, *, org_id: uuid.UUID, payload: OrgInvitationTokenRequest
) -> None:
    invitation = await _pending_invitation(db, org_id, payload, lock=True)
    invitation.rejected_at = utcnow()
    await record_audit_event(
        db,
        event_type="user.invitation_rejected",
        organization_id=org_id,
        target_type="organization_invitation",
        target_id=str(invitation.id),
    )
    await db.commit()


async def accept_org_invitation(
    db: AsyncSession, *, org_id: uuid.UUID, payload: OrgInvitationAcceptRequest
) -> OrgUserResponse:
    invitation = await _pending_invitation(db, org_id, payload, lock=True)
    user = await db.scalar(select(User).where(User.email == invitation.email).with_for_update())
    password = payload.password.get_secret_value()
    if user is None:
        if payload.full_name is None or len(password) < 10:
            raise ValidationError(
                "New accounts require a name and a password of at least 10 characters.",
                code="INVITATION_ACCOUNT_DETAILS_REQUIRED",
            )
        user = User(
            email=invitation.email,
            full_name=payload.full_name,
            password_hash=await run_in_threadpool(hash_password, password),
        )
    else:
        if not await run_in_threadpool(verify_password, password, user.password_hash):
            raise UnauthorizedError("Invalid account password.", code="AUTH_INVALID_CREDENTIALS")
        if not user.is_active:
            raise ForbiddenError("Account is inactive.", code="INVITATION_ACCOUNT_INACTIVE")
        if await _org_membership_exists(db, org_id, user.id):
            raise ConflictError(
                "User already belongs to the organization.", code="MEMBERSHIP_EXISTS"
            )

    now = utcnow()
    if ensure_utc(invitation.expires_at) <= now:
        raise NotFoundError(
            "Invitation is invalid or no longer available.", code="INVITATION_NOT_FOUND"
        )
    membership = OrganizationMembership(
        organization_id=org_id, user=user, role=invitation.role
    )
    db.add(membership)
    invitation.accepted_at = now
    try:
        await db.flush()
    except IntegrityError as exc:
        await db.rollback()
        raise ConflictError(
            "Account or membership changed. Retry acceptance with the current account details.",
            code="INVITATION_ACCOUNT_CONFLICT",
        ) from exc

    await record_audit_event(
        db,
        event_type="user.invitation_accepted",
        organization_id=org_id,
        actor_user_id=user.id,
        target_type="organization_invitation",
        target_id=str(invitation.id),
    )
    await db.commit()
    return _to_org_user_response(membership)
