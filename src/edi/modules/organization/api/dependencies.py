
from typing import Annotated

from fastapi import Depends
from sqlalchemy.orm import Session

from edi.infrastructure.database.session import get_db_session
from edi.modules.organization.application.use_cases.create_organization import (
    CreateOrganizationUseCase,
)
from edi.modules.organization.infrastructure.persist.repositories.db_organization_repository import (
    DBOrganizationRepository,
)

from edi.modules.organization.application.use_cases.get_organization_by_id import (
    GetOrganizationByIdUseCase,
)


def get_organization_repository(
    session: Annotated[Session, Depends(get_db_session)],
) -> DBOrganizationRepository:
    return DBOrganizationRepository(session)


def get_create_organization_use_case(
    repository: Annotated[
        DBOrganizationRepository,
        Depends(get_organization_repository),
    ],
) -> CreateOrganizationUseCase:
    return CreateOrganizationUseCase(repository)

def get_organization_by_id_use_case(
    repository: Annotated[
        DBOrganizationRepository,
        Depends(get_organization_repository),
    ],
) -> GetOrganizationByIdUseCase:
    return GetOrganizationByIdUseCase(repository)


