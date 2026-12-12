
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from edi.modules.organization.domain.entities.organization import Organization
from edi.modules.organization.domain.repositories.organization_repository import (
    OrganizationRepository,
)
from edi.modules.organization.infrastructure.persist.models.organization import (
    Organization as OrganizationModel,
)


class DBOrganizationRepository(OrganizationRepository):

    def __init__(self, session: Session):
        self.session = session

    def save(self, organization: Organization) -> Organization:
        model = self.session.get(OrganizationModel, organization.id)

        if model is None:
            model = OrganizationModel(id=organization.id)
            self.session.add(model)

        model.name = organization.name
        model.slug = organization.slug
        model.created_at = organization.created_at
        model.updated_at = organization.updated_at

        self.session.flush()

        return self._to_domain(model)

    def get_by_id(self, organization_id: UUID) -> Organization | None:
        model = self.session.get(OrganizationModel, organization_id)

        if model is None:
            return None

        return self._to_domain(model)

    def get_by_slug(self, slug: str) -> Organization | None:
        statement = select(OrganizationModel).where(
            OrganizationModel.slug == slug
        )

        model = self.session.scalar(statement)

        if model is None:
            return None

        return self._to_domain(model)

    def exists_by_slug(self, slug: str) -> bool:
        statement = select(OrganizationModel.id).where(
            OrganizationModel.slug == slug
        )

        return self.session.scalar(statement) is not None

    def delete(self, organization_id: UUID) -> None:
        model = self.session.get(OrganizationModel, organization_id)

        if model is not None:
            self.session.delete(model)

    @staticmethod
    def _to_domain(model: OrganizationModel) -> Organization:
        return Organization(
            id=model.id,
            name=model.name,
            slug=model.slug,
            created_at=model.created_at,
            updated_at=model.updated_at,
        )


