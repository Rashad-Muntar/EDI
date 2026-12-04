
import uuid
from datetime import datetime, timezone

import pytest

from edi.modules.organization.domain.entities.organization import Organization


def test_organization_can_be_created():
    organization = Organization(
        id=uuid.uuid4(),
        name="Acme Insurance",
        slug="acme-insurance",
        created_at=datetime.now(timezone.utc),
        updated_at=datetime.now(timezone.utc),
    )

    assert organization.name == "Acme Insurance"
    assert organization.slug == "acme-insurance"


def test_organization_cannot_have_empty_name():
    with pytest.raises(ValueError):
        Organization(
            id=uuid.uuid4(),
            name="",
            slug="acme-insurance",
            created_at=datetime.now(timezone.utc),
            updated_at=datetime.now(timezone.utc),
        )


def test_organization_can_be_renamed():
    organization = Organization(
        id=uuid.uuid4(),
        name="Acme Insurance",
        slug="acme-insurance",
        created_at=datetime.now(timezone.utc),
        updated_at=datetime.now(timezone.utc),
    )

    organization.rename("Acme General Insurance")

    assert organization.name == "Acme General Insurance"
