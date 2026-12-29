from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.modules.audit.schemas import AuditEventListResponse, AuditEventResponse
from app.modules.auth.deps import (
    get_current_auth_context,
    require_super_admin,
    verify_org_admin,
    verify_org_member,
)
from app.modules.auth.service import AuthContext
from app.modules.organizations.schemas import (
    OrganizationCreateRequest,
    OrganizationListResponse,
    OrganizationResponse,
    OrganizationUpdateRequest,
)
from app.modules.organizations.service import (
    create_organization,
    get_organization_by_id,
    list_org_audit_events,
    list_organizations,
    update_organization,
)

router = APIRouter(prefix="/organizations", tags=["Organizations"])


@router.get("", response_model=OrganizationListResponse, status_code=status.HTTP_200_OK)
async def list_all_organizations(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    ctx: AuthContext = Depends(require_super_admin),
    db: AsyncSession = Depends(get_db),
) -> OrganizationListResponse:
    """List all organizations (Platform Super Admin only)."""
    items, total = await list_organizations(db, limit=limit, offset=offset)
    return OrganizationListResponse(
        items=[OrganizationResponse.model_validate(item) for item in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.post("", response_model=OrganizationResponse, status_code=status.HTTP_201_CREATED)
async def create_org(
    payload: OrganizationCreateRequest,
    ctx: AuthContext = Depends(require_super_admin),
    db: AsyncSession = Depends(get_db),
) -> OrganizationResponse:
    """Create a new organization and optional initial Org Admin (Platform Super Admin only)."""
    org = await create_organization(db, payload=payload, actor=ctx)
    return OrganizationResponse.model_validate(org)


@router.get("/{org_id}", response_model=OrganizationResponse, status_code=status.HTTP_200_OK)
async def get_org(
    org_id: uuid.UUID,
    ctx: AuthContext = Depends(get_current_auth_context),
    db: AsyncSession = Depends(get_db),
) -> OrganizationResponse:
    """Get organization details (returns 404 for non-members to prevent tenant enumeration)."""
    await verify_org_member(ctx, org_id)
    org = await get_organization_by_id(db, org_id)
    return OrganizationResponse.model_validate(org)


@router.patch("/{org_id}", response_model=OrganizationResponse, status_code=status.HTTP_200_OK)
async def update_org(
    org_id: uuid.UUID,
    payload: OrganizationUpdateRequest,
    ctx: AuthContext = Depends(require_super_admin),
    db: AsyncSession = Depends(get_db),
) -> OrganizationResponse:
    """Update or deactivate an organization (Platform Super Admin only)."""
    org = await update_organization(db, org_id=org_id, payload=payload, actor=ctx)
    return OrganizationResponse.model_validate(org)


@router.get(
    "/{org_id}/audit-events",
    response_model=AuditEventListResponse,
    status_code=status.HTTP_200_OK,
)
async def get_audit_events(
    org_id: uuid.UUID,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    ctx: AuthContext = Depends(get_current_auth_context),
    db: AsyncSession = Depends(get_db),
) -> AuditEventListResponse:
    """List security and administrative audit events for an organization (FR-008)."""
    await verify_org_admin(ctx, org_id)
    items, total = await list_org_audit_events(db, org_id=org_id, limit=limit, offset=offset)
    return AuditEventListResponse(
        items=[
            AuditEventResponse(
                id=ev.id,
                organization_id=ev.organization_id,
                actor_user_id=ev.actor_user_id,
                event_type=ev.event_type,
                target_type=ev.target_type,
                target_id=ev.target_id,
                correlation_id=ev.correlation_id,
                metadata=ev.event_metadata,
                created_at=ev.created_at,
            )
            for ev in items
        ],
        total=total,
        limit=limit,
        offset=offset,
    )
