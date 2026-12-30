from __future__ import annotations

import uuid
from typing import Literal

from pydantic import BaseModel, EmailStr, Field

OrgRole = Literal["org_admin", "employee"]


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=256)
    organization_id: uuid.UUID | None = None


class RefreshRequest(BaseModel):
    refresh_token: str | None = Field(default=None, min_length=16, max_length=512)


class SwitchOrganizationRequest(BaseModel):
    organization_id: uuid.UUID


class MembershipSummary(BaseModel):
    organization_id: uuid.UUID
    organization_name: str
    organization_slug: str
    role: OrgRole


class UserProfileResponse(BaseModel):
    id: uuid.UUID
    email: str
    full_name: str
    is_super_admin: bool
    is_active: bool
    active_organization_id: uuid.UUID | None
    active_organization_role: OrgRole | None
    memberships: list[MembershipSummary]


class TokenResponse(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int
    user: UserProfileResponse
