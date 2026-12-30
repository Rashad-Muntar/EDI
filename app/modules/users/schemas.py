from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, EmailStr, Field, SecretStr, StringConstraints

OrgRole = Literal["org_admin", "employee"]


class OrgUserCreateRequest(BaseModel):
    email: EmailStr
    full_name: str = Field(min_length=1, max_length=200)
    password: str | None = Field(default=None, min_length=10, max_length=256)
    role: OrgRole = "employee"


class OrgUserUpdateRequest(BaseModel):
    full_name: str | None = Field(default=None, min_length=1, max_length=200)
    role: OrgRole | None = None
    is_active: bool | None = None


class OrgUserResponse(BaseModel):
    user_id: uuid.UUID
    organization_id: uuid.UUID
    email: str
    full_name: str
    role: OrgRole
    membership_active: bool
    user_active: bool
    last_login_at: datetime | None
    created_at: datetime


class OrgUserListResponse(BaseModel):
    items: list[OrgUserResponse]
    total: int
    limit: int
    offset: int


InvitationStatus = Literal["pending", "accepted", "rejected", "revoked", "expired"]


class OrgInvitationCreateRequest(BaseModel):
    email: EmailStr
    role: OrgRole = "employee"


class OrgInvitationTokenRequest(BaseModel):
    token: SecretStr = Field(min_length=64, max_length=64)


class OrgInvitationAcceptRequest(OrgInvitationTokenRequest):
    password: SecretStr = Field(min_length=1, max_length=256)
    terms_accepted: Literal[True]
    full_name: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)
    ] | None = None


class OrgInvitationPreviewResponse(BaseModel):
    organization_name: str
    role: OrgRole
    existing_account: bool
    terms: str


class OrgInvitationResponse(BaseModel):
    id: uuid.UUID
    organization_id: uuid.UUID
    email: str
    role: OrgRole
    status: InvitationStatus
    created_at: datetime
    expires_at: datetime


class OrgInvitationCreatedResponse(OrgInvitationResponse):
    token: str


class OrgInvitationListResponse(BaseModel):
    items: list[OrgInvitationResponse]
    total: int
    limit: int
    offset: int
