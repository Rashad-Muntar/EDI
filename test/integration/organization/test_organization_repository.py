
import uuid
from datetime import datetime, timezone

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from edi.infrastructure.database.base import Base
from edi.modules.organization.domain.entities.organization import Organization
from edi.modules.organization.infrastructure.persist.repositories.db_organization_repository import (
    DBOrganizationRepository,
)


@pytest.fixture
def session():
    engine = create_engine("sqlite+pysqlite:///:memory:")

    Base.metadata.create_all(engine)

    with Session(engine) as session:
        yield session

    engine.dispose()


def test_save_and_retrieve_organization(session):
    repository = DBOrganizationRepository(session)

    organization = Organization(
        id=uuid.uuid4(),
        name="Acme Insurance",
        slug="acme-insurance",
        created_at=datetime.now(timezone.utc),
        updated_at=datetime.now(timezone.utc),
    )

    repository.save(organization)
    session.commit()

    retrieved = repository.get_by_id(organization.id)

    assert retrieved is not None
    assert retrieved.name == "Acme Insurance"
    assert retrieved.slug == "acme-insurance"


def test_get_by_slug(session):
    repository = DBOrganizationRepository(session)

    organization = Organization(
        id=uuid.uuid4(),
        name="Acme Insurance",
        slug="acme-insurance",
        created_at=datetime.now(timezone.utc),
        updated_at=datetime.now(timezone.utc),
    )

    repository.save(organization)
    session.commit()

    retrieved = repository.get_by_slug("acme-insurance")

    assert retrieved is not None
    assert retrieved.id == organization.id


def test_exists_by_slug(session):
    repository = DBOrganizationRepository(session)

    organization = Organization(
        id=uuid.uuid4(),
        name="Acme Insurance",
        slug="acme-insurance",
        created_at=datetime.now(timezone.utc),
        updated_at=datetime.now(timezone.utc),
    )

    repository.save(organization)
    session.commit()

    assert repository.exists_by_slug("acme-insurance") is True
    assert repository.exists_by_slug("unknown-company") is False
