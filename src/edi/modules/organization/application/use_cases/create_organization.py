
import uuid
from datetime import datetime, timezone

from edi.modules.organization.application.dto.organization_dto import (
    CreateOrganizationRequest,
    OrganizationResponse,
)
from edi.modules.organization.domain.entities.organization import Organization
from edi.modules.organization.domain.repositories.organization_repository import (
    OrganizationRepository,
)


class CreateOrganizationUseCase:

    def __init__(self, repository: OrganizationRepository):
        self.repository = repository

    def execute(
        self,
        request: CreateOrganizationRequest,
    ) -> OrganizationResponse:

        if self.repository.exists_by_slug(request.slug):
            raise ValueError(
                f"An organization with slug '{request.slug}' already exists."
            )

        now = datetime.now(timezone.utc)

        organization = Organization(
            id=uuid.uuid4(),
            name=request.name,
            slug=request.slug,
            created_at=now,
            updated_at=now,
        )

        saved_organization = self.repository.save(organization)

        return OrganizationResponse(
            id=saved_organization.id,
            name=saved_organization.name,
            slug=saved_organization.slug,
            created_at=saved_organization.created_at,
            updated_at=saved_organization.updated_at,
        )


