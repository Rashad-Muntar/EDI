from __future__ import annotations

from fastapi import APIRouter, Depends, Request, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.errors import UnauthorizedError
from app.db.session import get_db
from app.modules.auth.deps import get_current_auth_context
from app.modules.auth.schemas import (
    LoginRequest,
    RefreshRequest,
    SwitchOrganizationRequest,
    TokenResponse,
    UserProfileResponse,
)
from app.modules.auth.service import (
    AuthContext,
    authenticate_user,
    refresh_auth_session,
    revoke_session,
    switch_active_organization,
)

router = APIRouter(prefix="/auth", tags=["Authentication"])


def _set_refresh_cookie(response: Response, settings: Settings, raw_token: str) -> None:
    response.set_cookie(
        key=settings.refresh_cookie_name,
        value=raw_token,
        max_age=settings.refresh_token_ttl_days * 86400,
        httponly=True,
        secure=settings.cookie_secure,
        samesite=settings.cookie_samesite,
        path=f"{settings.api_v1_prefix}/auth",
    )


def _clear_refresh_cookie(response: Response, settings: Settings) -> None:
    response.delete_cookie(
        key=settings.refresh_cookie_name,
        path=f"{settings.api_v1_prefix}/auth",
        httponly=True,
        secure=settings.cookie_secure,
        samesite=settings.cookie_samesite,
    )


@router.post("/login", response_model=TokenResponse, status_code=status.HTTP_200_OK)
async def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> TokenResponse:
    """Authenticate a user and establish a revocable server-side session (FR-001)."""
    user_agent = request.headers.get("User-Agent")
    ip_address = request.client.host if request.client else None

    issued = await authenticate_user(
        db,
        settings,
        email=str(payload.email),
        password=payload.password,
        organization_id=payload.organization_id,
        user_agent=user_agent,
        ip_address=ip_address,
    )
    _set_refresh_cookie(response, settings, issued.refresh_token)
    return TokenResponse(
        access_token=issued.access_token,
        expires_in=issued.expires_in,
        user=issued.context.to_profile_response(),
    )


@router.post("/refresh", response_model=TokenResponse, status_code=status.HTTP_200_OK)
async def refresh(
    request: Request,
    response: Response,
    payload: RefreshRequest | None = None,
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> TokenResponse:
    """Rotate refresh token cookie (or explicit body token) and issue a new access token."""
    raw_token = request.cookies.get(settings.refresh_cookie_name)
    if not raw_token and payload is not None:
        raw_token = payload.refresh_token
    if not raw_token:
        raise UnauthorizedError("Refresh token is missing.", code="AUTH_REFRESH_REQUIRED")

    issued = await refresh_auth_session(db, settings, raw_refresh_token=raw_token)
    _set_refresh_cookie(response, settings, issued.refresh_token)
    return TokenResponse(
        access_token=issued.access_token,
        expires_in=issued.expires_in,
        user=issued.context.to_profile_response(),
    )


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(
    response: Response,
    ctx: AuthContext = Depends(get_current_auth_context),
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> Response:
    """Revoke the active session immediately and clear the refresh cookie (FR-002)."""
    await revoke_session(
        db,
        session_id=ctx.session_id,
        actor_user_id=ctx.user_id,
        organization_id=ctx.active_organization_id,
    )
    _clear_refresh_cookie(response, settings)
    response.status_code = status.HTTP_204_NO_CONTENT
    return response


@router.post(
    "/switch-organization",
    response_model=TokenResponse,
    status_code=status.HTTP_200_OK,
)
async def switch_organization(
    payload: SwitchOrganizationRequest,
    response: Response,
    ctx: AuthContext = Depends(get_current_auth_context),
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> TokenResponse:
    """Switch active organization context after validating membership (FR-003, FR-006)."""
    issued = await switch_active_organization(
        db,
        settings,
        context=ctx,
        organization_id=payload.organization_id,
    )
    _set_refresh_cookie(response, settings, issued.refresh_token)
    return TokenResponse(
        access_token=issued.access_token,
        expires_in=issued.expires_in,
        user=issued.context.to_profile_response(),
    )


@router.get("/me", response_model=UserProfileResponse, status_code=status.HTTP_200_OK)
async def me(
    ctx: AuthContext = Depends(get_current_auth_context),
) -> UserProfileResponse:
    """Return the authenticated user's profile and active organization memberships."""
    return ctx.to_profile_response()
