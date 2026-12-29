from __future__ import annotations

import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, Query, Response, status
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import DependencyUnavailableError
from app.db.base import utcnow
from app.db.session import get_db
from app.modules.auth.deps import get_current_auth_context
from app.modules.auth.service import AuthContext
from app.modules.ingestion.models import JobStatus, ProcessingJob
from app.modules.ingestion.service import (
    FAILURE_MESSAGES,
    RETRYABLE_FAILURES,
    enqueue_existing_document,
    get_job,
    job_failure,
    list_jobs,
    requeue_job,
)

router = APIRouter(prefix="/organizations/{org_id}/ingestion/jobs", tags=["Ingestion"])


class JobResponse(BaseModel):
    id: uuid.UUID
    document_id: uuid.UUID
    status: JobStatus
    attempts: int
    failure_code: str | None = None
    failure_message: str | None = None
    can_retry: bool
    created_at: datetime
    updated_at: datetime

    @classmethod
    def from_job(cls, job: ProcessingJob, now: datetime) -> JobResponse:
        failure = job_failure(job, now)
        return cls(
            id=job.id,
            document_id=job.document_id,
            status=JobStatus.FAILED if failure else JobStatus(job.status),
            attempts=job.attempts,
            failure_code=failure,
            failure_message=FAILURE_MESSAGES.get(failure) if failure else None,
            can_retry=failure in RETRYABLE_FAILURES,
            created_at=job.created_at,
            updated_at=job.updated_at,
        )


class JobListResponse(BaseModel):
    items: list[JobResponse]
    total: int
    limit: int
    offset: int


class EnqueueRequest(BaseModel):
    document_id: uuid.UUID


class EnqueueResponse(BaseModel):
    id: uuid.UUID


@router.post("", status_code=status.HTTP_202_ACCEPTED, response_model=EnqueueResponse)
async def enqueue_document(
    org_id: uuid.UUID,
    payload: EnqueueRequest,
    actor: AuthContext = Depends(get_current_auth_context),
    db: AsyncSession = Depends(get_db),
) -> EnqueueResponse:
    job_id = await enqueue_existing_document(
        db, actor=actor, org_id=org_id, document_id=payload.document_id
    )
    return EnqueueResponse(id=job_id)


@router.get("", response_model=JobListResponse)
async def jobs(
    org_id: uuid.UUID,
    response: Response,
    job_status: JobStatus | None = Query(default=None, alias="status"),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    actor: AuthContext = Depends(get_current_auth_context),
    db: AsyncSession = Depends(get_db),
) -> JobListResponse:
    now = utcnow()
    items, total = await list_jobs(
        db, actor=actor, org_id=org_id, status=job_status, limit=limit, offset=offset, now=now
    )
    response.headers["Cache-Control"] = "private, no-store"
    return JobListResponse(
        items=[JobResponse.from_job(job, now) for job in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/{job_id}", response_model=JobResponse)
async def job_details(
    org_id: uuid.UUID,
    job_id: uuid.UUID,
    response: Response,
    actor: AuthContext = Depends(get_current_auth_context),
    db: AsyncSession = Depends(get_db),
) -> JobResponse:
    job = await get_job(db, actor=actor, org_id=org_id, job_id=job_id)
    response.headers["Cache-Control"] = "private, no-store"
    return JobResponse.from_job(job, utcnow())


@router.post("/{job_id}/retry", status_code=status.HTTP_202_ACCEPTED)
async def retry(
    org_id: uuid.UUID,
    job_id: uuid.UUID,
    actor: AuthContext = Depends(get_current_auth_context),
    db: AsyncSession = Depends(get_db),
) -> Response:
    if not await requeue_job(db, actor=actor, org_id=org_id, job_id=job_id):
        raise DependencyUnavailableError(
            "The queue is unavailable. Retry the job when it is ready.", code="QUEUE_UNAVAILABLE"
        )
    return Response(status_code=status.HTTP_202_ACCEPTED)


@router.post("/{job_id}/reprocess", status_code=status.HTTP_202_ACCEPTED)
async def reprocess(
    org_id: uuid.UUID,
    job_id: uuid.UUID,
    actor: AuthContext = Depends(get_current_auth_context),
    db: AsyncSession = Depends(get_db),
) -> Response:
    if not await requeue_job(db, actor=actor, org_id=org_id, job_id=job_id, reprocess=True):
        raise DependencyUnavailableError(
            "The queue is unavailable. Retry the job when it is ready.", code="QUEUE_UNAVAILABLE"
        )
    return Response(status_code=status.HTTP_202_ACCEPTED)
