
import pytest

from edi.modules.organization.domain.repositories.organization_repository import (
    OrganizationRepository,
)


def test_repository_cannot_be_instantiated_without_implementation():
    with pytest.raises(TypeError):
        OrganizationRepository()
