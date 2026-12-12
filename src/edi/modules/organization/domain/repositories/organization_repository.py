
from abc import ABC, abstractmethod
from uuid import UUID

from edi.modules.organization.domain.entities.organization import Organization


class OrganizationRepository(ABC):

    @abstractmethod
    def save(self, organization: Organization) -> Organization:
        """Save a new organization or update an existing one."""
        raise NotImplementedError

    @abstractmethod
    def get_by_id(self, organization_id: UUID) -> Organization | None:
        """Retrieve an organization by its ID."""
        raise NotImplementedError

    @abstractmethod
    def get_by_slug(self, slug: str) -> Organization | None:
        """Retrieve an organization by its unique slug."""
        raise NotImplementedError

    @abstractmethod
    def exists_by_slug(self, slug: str) -> bool:
        """Check whether an organization with this slug exists."""
        raise NotImplementedError

    @abstractmethod
    def delete(self, organization_id: UUID) -> None:
        """Delete an organization by its ID."""
        raise NotImplementedError


    @abstractmethod
    def list_all(self, offset: int, limit: int) -> list[Organization]:
        """Retrieve a page of organizations."""
        raise NotImplementedError

    @abstractmethod
    def count(self) -> int:
        """Return the total number of organizations."""
        raise NotImplementedError


