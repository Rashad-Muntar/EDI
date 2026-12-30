from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.db.session import get_db
from app.modules.auth.deps import get_current_auth_context, verify_org_admin
from app.modules.auth.service import AuthContext
from app.modules.users.schemas import (
    OrgInvitationAcceptRequest,
    OrgInvitationCreatedResponse,
    OrgInvitationCreateRequest,
    OrgInvitationListResponse,
    OrgInvitationPreviewResponse,
    OrgInvitationTokenRequest,
    OrgUserCreateRequest,
    OrgUserListResponse,
    OrgUserResponse,
    OrgUserUpdateRequest,
)
from app.modules.users.service import (
    accept_org_invitation,
    create_org_invitation,
    create_org_user,
    deactivate_org_user,
    list_org_invitations,
    list_org_users,
    preview_org_invitation,
    reject_org_invitation,
    revoke_org_invitation,
    update_org_user,
)

router = APIRouter(prefix="/organizations/{org_id}/users", tags=["Users"])


@router.post(
    "/invitations",
    response_model=OrgInvitationCreatedResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_invitation(
    org_id: uuid.UUID,
    payload: OrgInvitationCreateRequest,
    response: Response,
    ctx: AuthContext = Depends(get_current_auth_context),
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> OrgInvitationCreatedResponse:
    await verify_org_admin(ctx, org_id)
    response.headers["Cache-Control"] = "no-store"
    return await create_org_invitation(
        db, org_id=org_id, payload=payload, actor=ctx, settings=settings
    )


@router.get("/invitations", response_model=OrgInvitationListResponse)
async def list_invitations(
    org_id: uuid.UUID,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    ctx: AuthContext = Depends(get_current_auth_context),
    db: AsyncSession = Depends(get_db),
) -> OrgInvitationListResponse:
    await verify_org_admin(ctx, org_id)
    return await list_org_invitations(db, org_id=org_id, limit=limit, offset=offset)


@router.post("/invitations/accept", response_model=OrgUserResponse)
async def accept_invitation(
    org_id: uuid.UUID,
    payload: OrgInvitationAcceptRequest,
    db: AsyncSession = Depends(get_db),
) -> OrgUserResponse:
    return await accept_org_invitation(db, org_id=org_id, payload=payload)


@router.post("/invitations/preview", response_model=OrgInvitationPreviewResponse)
async def preview_invitation(
    org_id: uuid.UUID,
    payload: OrgInvitationTokenRequest,
    response: Response,
    db: AsyncSession = Depends(get_db),
) -> OrgInvitationPreviewResponse:
    response.headers["Cache-Control"] = "no-store"
    return await preview_org_invitation(db, org_id=org_id, payload=payload)


@router.post("/invitations/reject", status_code=status.HTTP_204_NO_CONTENT)
async def reject_invitation(
    org_id: uuid.UUID,
    payload: OrgInvitationTokenRequest,
    db: AsyncSession = Depends(get_db),
) -> None:
    await reject_org_invitation(db, org_id=org_id, payload=payload)


@router.delete("/invitations/{invitation_id}", status_code=status.HTTP_204_NO_CONTENT)
async def revoke_invitation(
    org_id: uuid.UUID,
    invitation_id: uuid.UUID,
    ctx: AuthContext = Depends(get_current_auth_context),
    db: AsyncSession = Depends(get_db),
) -> None:
    await verify_org_admin(ctx, org_id)
    await revoke_org_invitation(db, org_id=org_id, invitation_id=invitation_id, actor=ctx)


@router.get("", response_model=OrgUserListResponse, status_code=status.HTTP_200_OK)
async def list_users_in_org(
    org_id: uuid.UUID,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    ctx: AuthContext = Depends(get_current_auth_context),
    db: AsyncSession = Depends(get_db),
) -> OrgUserListResponse:
    """List users/memberships belonging to org_id (Org Admin or Super Admin)."""
    await verify_org_admin(ctx, org_id)
    items, total = await list_org_users(db, org_id=org_id, limit=limit, offset=offset)
    return OrgUserListResponse(items=items, total=total, limit=limit, offset=offset)


@router.post("", response_model=OrgUserResponse, status_code=status.HTTP_201_CREATED)
async def create_user_in_org(
    org_id: uuid.UUID,
    payload: OrgUserCreateRequest,
    ctx: AuthContext = Depends(get_current_auth_context),
    db: AsyncSession = Depends(get_db),
) -> OrgUserResponse:
    """Create a new user (or attach existing as Super Admin) within org_id (FR-005)."""
    await verify_org_admin(ctx, org_id)
    return await create_org_user(db, org_id=org_id, payload=payload, actor=ctx)


@router.patch("/{user_id}", response_model=OrgUserResponse, status_code=status.HTTP_200_OK)
async def update_user_in_org(
    org_id: uuid.UUID,
    user_id: uuid.UUID,
    payload: OrgUserUpdateRequest,
    ctx: AuthContext = Depends(get_current_auth_context),
    db: AsyncSession = Depends(get_db),
) -> OrgUserResponse:
    """Update membership role, status, or full name within org_id (FR-005)."""
    await verify_org_admin(ctx, org_id)
    return await update_org_user(db, org_id=org_id, user_id=user_id, payload=payload, actor=ctx)


@router.post(
    "/{user_id}/deactivate",
    response_model=OrgUserResponse,
    status_code=status.HTTP_200_OK,
)
async def deactivate_user_in_org(
    org_id: uuid.UUID,
    user_id: uuid.UUID,
    ctx: AuthContext = Depends(get_current_auth_context),
    db: AsyncSession = Depends(get_db),
) -> OrgUserResponse:
    """Deactivate a user within org_id and revoke their org sessions immediately (FR-005)."""
    await verify_org_admin(ctx, org_id)
    return await deactivate_org_user(db, org_id=org_id, user_id=user_id, actor=ctx)
