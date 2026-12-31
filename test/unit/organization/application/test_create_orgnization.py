
from datetime import datetime, timezone
from unittest.mock import create_autospec
from uuid import uuid4

import pytest

from edi.modules.organization.application.dto.organization_dto import (
    CreateOrganizationRequest,
)
from edi.modules.organization.application.use_cases.create_organization import (
    CreateOrganizationUseCase,
)
from edi.modules.organization.domain.entities.organization import Organization
from edi.modules.organization.domain.repositories.organization_repository import (
    OrganizationRepository,
)


def test_create_organization():
    repository = create_autospec(OrganizationRepository)
    repository.exists_by_slug.return_value = False

    now = datetime.now(timezone.utc)

    repository.save.side_effect = lambda organization: organization

    use_case = CreateOrganizationUseCase(repository)

    result = use_case.execute(
        CreateOrganizationRequest(
            name="Acme Insurance",
            slug="acme-insurance",
        )
    )

    assert result.name == "Acme Insurance"
    assert result.slug == "acme-insurance"

    repository.exists_by_slug.assert_called_once_with("acme-insurance")
    repository.save.assert_called_once()


def test_create_organization_rejects_duplicate_slug():
    repository = create_autospec(OrganizationRepository)
    repository.exists_by_slug.return_value = True

    use_case = CreateOrganizationUseCase(repository)

    with pytest.raises(ValueError, match="already exists"):
        use_case.execute(
            CreateOrganizationRequest(
                name="Acme Insurance",
                slug="acme-insurance",
            )
        )

    repository.save.assert_not_called()
