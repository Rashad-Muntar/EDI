
from dataclasses import dataclass
from uuid import UUID
from datetime import datetime


@dataclass(frozen=True)
class CreateOrganizationRequest:
    name: str
    slug: str


@dataclass(frozen=True)
class OrganizationResponse:
    id: UUID
    name: str
    slug: str
    created_at: datetime
    updated_at: datetime

@dataclass(frozen=True)
class OrganizationListResponse:
    items: list[OrganizationResponse]
    total: int
    page: int
    page_size: int
    total_pages: int

