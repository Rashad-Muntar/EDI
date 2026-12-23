from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.modules.auth.deps import get_current_auth_context, verify_org_admin
from app.modules.auth.service import AuthContext
from app.modules.users.schemas import (
    OrgUserCreateRequest,
    OrgUserListResponse,
    OrgUserResponse,
    OrgUserUpdateRequest,
)
from app.modules.users.service import (
    create_org_user,
    deactivate_org_user,
    list_org_users,
    update_org_user,
)

router = APIRouter(prefix="/organizations/{org_id}/users", tags=["Users"])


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
