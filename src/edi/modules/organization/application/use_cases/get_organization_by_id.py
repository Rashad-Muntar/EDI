
from uuid import UUID

from edi.modules.organization.application.dto.organization_dto import (
    OrganizationResponse,
)
from edi.modules.organization.domain.repositories.organization_repository import (
    OrganizationRepository,
)


class OrganizationNotFoundError(Exception):
    pass


class GetOrganizationByIdUseCase:

    def __init__(self, repository: OrganizationRepository):
        self.repository = repository

    def execute(self, organization_id: UUID) -> OrganizationResponse:
        organization = self.repository.get_by_id(organization_id)

        if organization is None:
            raise OrganizationNotFoundError(
                f"Organization with ID '{organization_id}' was not found."
            )

        return OrganizationResponse(
            id=organization.id,
            name=organization.name,
            slug=organization.slug,
            created_at=organization.created_at,
            updated_at=organization.updated_at,
        )


