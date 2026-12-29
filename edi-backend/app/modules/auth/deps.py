from __future__ import annotations

import uuid
from collections.abc import Callable

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.config import Settings, get_settings
from app.core.errors import ForbiddenError, NotFoundError, UnauthorizedError
from app.core.security import decode_access_token
from app.db.base import utcnow
from app.db.session import get_db
from app.modules.auth.models import AuthSession
from app.modules.auth.service import AuthContext, build_auth_context, ensure_utc

_bearer_scheme = HTTPBearer(auto_error=False)


async def get_current_auth_context(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> AuthContext:
    """Authenticate Bearer JWT and verify the backing session is still active."""
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise UnauthorizedError("Authentication required.", code="AUTH_REQUIRED")

    payload = decode_access_token(
        credentials.credentials,
        secret_key=settings.jwt_secret_key,
        algorithm=settings.jwt_algorithm,
    )

    try:
        user_id = uuid.UUID(str(payload["sub"]))
        session_id = uuid.UUID(str(payload["sid"]))
    except ValueError as exc:
        raise UnauthorizedError("Invalid access token claims.", code="AUTH_INVALID_TOKEN") from exc

    session = (
        await db.execute(
            select(AuthSession)
            .options(selectinload(AuthSession.user))
            .where(AuthSession.id == session_id, AuthSession.user_id == user_id)
        )
    ).scalar_one_or_none()

    now = utcnow()
    if (
        session is None
        or session.revoked_at is not None
        or ensure_utc(session.expires_at) <= now
        or not session.user.is_active
    ):
        raise UnauthorizedError("Session is invalid or revoked.", code="AUTH_SESSION_REVOKED")

    return await build_auth_context(
        db,
        user=session.user,
        session_id=session.id,
        active_org_id=session.active_organization_id,
    )


async def require_super_admin(
    ctx: AuthContext = Depends(get_current_auth_context),
) -> AuthContext:
    """Allow only Platform Super Admins (FR-004)."""
    if not ctx.is_super_admin:
        raise ForbiddenError("Platform Super Admin access required.", code="SUPER_ADMIN_REQUIRED")
    return ctx


def require_org_member(org_id_param: str = "org_id") -> Callable[..., AuthContext]:
    """Dependency factory verifying organization membership (returns 404 on cross-org probe)."""

    async def _guard(
        org_id: uuid.UUID,
        ctx: AuthContext = Depends(get_current_auth_context),
    ) -> AuthContext:
        if ctx.is_super_admin:
            return ctx
        if ctx.membership_for(org_id) is None:
            raise NotFoundError("Organization not found.", code="ORG_NOT_FOUND")
        return ctx

    _guard.__annotations__["org_id"] = uuid.UUID
    return _guard  # type: ignore[return-value]


async def verify_org_member(ctx: AuthContext, org_id: uuid.UUID) -> None:
    """Verify caller belongs to org_id (or is super admin). Raises 404 for cross-org access."""
    if ctx.is_super_admin:
        return
    if ctx.membership_for(org_id) is None:
        raise NotFoundError("Organization not found.", code="ORG_NOT_FOUND")


async def verify_org_admin(ctx: AuthContext, org_id: uuid.UUID) -> None:
    """Verify caller is Org Admin for org_id (or super admin).

    Returns 404 for cross-org probes (no tenant enumeration) and 403 for employees in same org.
    """
    if ctx.is_super_admin:
        return
    membership = ctx.membership_for(org_id)
    if membership is None:
        raise NotFoundError("Organization not found.", code="ORG_NOT_FOUND")
    if membership.role != "org_admin":
        raise ForbiddenError("Organization Admin access required.", code="ORG_ADMIN_REQUIRED")
