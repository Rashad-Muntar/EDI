
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.exc import IntegrityError

from edi.modules.organization.api.dependencies import (
    get_create_organization_use_case,
)
from edi.modules.organization.api.schemas.organization_schema import (
    CreateOrganizationRequestSchema,
    OrganizationResponseSchema,
)
from edi.modules.organization.application.dto.organization_dto import (
    CreateOrganizationRequest,
)
from edi.modules.organization.application.use_cases.create_organization import (
    CreateOrganizationUseCase,
)

from edi.modules.organization.api.dependencies import (
    get_organization_by_id_use_case,
)
from edi.modules.organization.application.use_cases.get_organization_by_id import (
    GetOrganizationByIdUseCase,
    OrganizationNotFoundError,
)


router = APIRouter(
    prefix="/organizations",
    tags=["Organizations"],
)


@router.post(
    "",
    response_model=OrganizationResponseSchema,
    status_code=status.HTTP_201_CREATED,
)
def create_organization(
    request: CreateOrganizationRequestSchema,
    use_case: Annotated[
        CreateOrganizationUseCase,
        Depends(get_create_organization_use_case),
    ],
):
    try:
        result = use_case.execute(
            CreateOrganizationRequest(
                name=request.name,
                slug=request.slug,
            )
        )

        return result

    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc

    except IntegrityError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An organization with this slug already exists.",
        ) from exc



@router.get(
    "/{organization_id}",
    response_model=OrganizationResponseSchema,
    status_code=status.HTTP_200_OK,
)
def get_organization_by_id(
    organization_id: UUID,
    use_case: Annotated[
        GetOrganizationByIdUseCase,
        Depends(get_organization_by_id_use_case),
    ],
):
    try:
        return use_case.execute(organization_id)

    except OrganizationNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc




