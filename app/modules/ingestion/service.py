from __future__ import annotations

import math
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from time import perf_counter

from billiard.exceptions import SoftTimeLimitExceeded
from kombu.exceptions import OperationalError
from redis.exceptions import RedisError
from sqlalchemy import and_, case, delete, func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from app.core.config import Settings, get_settings
from app.core.errors import ConflictError, ForbiddenError, NotFoundError
from app.core.logging import JOB_CORRELATION_HEADER, get_logger, job_log_headers
from app.db.base import utcnow
from app.modules.audit.service import record_audit_event
from app.modules.auth.service import AuthContext, ensure_utc
from app.modules.documents.models.document import Document, DocumentStatus
from app.modules.documents.storage import LocalOriginalFileStorage, original_storage
from app.modules.ingestion.extraction import ExtractionError, PageText, extract_text
from app.modules.ingestion.indexing import (
    INDEX_PROFILE,
    IndexedChunk,
    IndexingError,
    build_index,
    get_embedding_provider,
)
from app.modules.ingestion.models import DocumentChunk, ExtractedPage, JobStatus, ProcessingJob
from app.worker.celery_app import INGESTION_TASK, WORKER_TIME_LIMIT, celery_app

MAX_ATTEMPTS = 3
WORKER_LEASE = timedelta(seconds=WORKER_TIME_LIMIT + 30)
DISPATCH_GRACE = timedelta(minutes=1)
QUEUE_GRACE = timedelta(minutes=15)
RETRYABLE_FAILURES = {
    "QUEUE_UNAVAILABLE",
    "QUEUE_UNCONFIRMED",
    "QUEUE_TIMEOUT",
    "ORIGINAL_UNAVAILABLE",
    "WORKER_INTERRUPTED",
    "PROCESSING_TIMEOUT",
    "OCR_REQUIRED",
    "OCR_UNAVAILABLE",
    "OCR_TIMEOUT",
    "OCR_FAILED",
    "EMBEDDING_UNAVAILABLE",
    "EMBEDDING_INCOMPATIBLE",
}
FAILURE_MESSAGES = {
    "QUEUE_UNAVAILABLE": "The queue was unavailable. Retry when the queue is ready.",
    "QUEUE_UNCONFIRMED": "The queue did not confirm delivery. Retry the job.",
    "QUEUE_TIMEOUT": "The job has been waiting too long for a worker.",
    "ORIGINAL_UNAVAILABLE": "The worker could not read the original file.",
    "WORKER_INTERRUPTED": "The worker stopped before completing extraction.",
    "PROCESSING_TIMEOUT": "Text extraction exceeded the worker time limit.",
    "INVALID_ORIGINAL": "The file could not be read as a supported PDF or DOCX.",
    "OCR_REQUIRED": "This PDF was processed before OCR was available. Retry the job to use OCR.",
    "OCR_UNAVAILABLE": "The worker's OCR tools or temporary storage are unavailable.",
    "OCR_TIMEOUT": "Page rendering or text recognition exceeded its time limit.",
    "OCR_RENDER_FAILED": "A scanned PDF page could not be rendered.",
    "OCR_FAILED": "The worker could not run text recognition on a scanned page.",
    "NO_EXTRACTABLE_TEXT": "The document has no extractable text.",
    "EXTRACTED_TEXT_LIMIT": "The document exceeds the extraction text limit.",
    "EMBEDDING_UNAVAILABLE": "The worker could not load or run the local embedding model.",
    "EMBEDDING_INCOMPATIBLE": "The embedding model or vector does not match the index profile.",
    "EMBEDDING_INPUT_LIMIT": "The document exceeds the embedding input limit.",
    "NO_INDEXABLE_TEXT": "The extracted text did not yield indexable chunks.",
}
logger = get_logger(__name__)


@dataclass(frozen=True)
class Delivery:
    organization_id: uuid.UUID
    job_id: uuid.UUID
    generation: int
    attempts: int

    @classmethod
    def from_job(cls, job: ProcessingJob) -> Delivery:
        return cls(job.organization_id, job.id, job.generation, job.attempts)


def add_extraction_job(db: AsyncSession, *, org_id: uuid.UUID, document_id: uuid.UUID) -> Delivery:
    job_id = uuid.uuid4()
    db.add(ProcessingJob(id=job_id, organization_id=org_id, document_id=document_id))
    return Delivery(org_id, job_id, generation=1, attempts=0)


def _require_admin(actor: AuthContext, org_id: uuid.UUID) -> None:
    membership = actor.membership_for(org_id)
    if membership is None:
        raise NotFoundError("Organization not found.", code="ORG_NOT_FOUND")
    if membership.role != "org_admin":
        raise ForbiddenError("Organization admin access required.", code="ORG_ADMIN_REQUIRED")


def job_failure(job: ProcessingJob, now: datetime) -> str | None:
    age = now - ensure_utc(job.updated_at)
    if job.status == JobStatus.QUEUED:
        if job.dispatched_at is None and age >= DISPATCH_GRACE:
            return "QUEUE_UNCONFIRMED"
        if age >= QUEUE_GRACE:
            return "QUEUE_TIMEOUT"
    if job.status == JobStatus.PROCESSING and age >= WORKER_LEASE:
        return "WORKER_INTERRUPTED"
    return job.failure_code if job.status == JobStatus.FAILED else None


async def list_jobs(
    db: AsyncSession,
    *,
    actor: AuthContext,
    org_id: uuid.UUID,
    status: JobStatus | None,
    limit: int,
    offset: int,
    now: datetime,
) -> tuple[list[ProcessingJob], int]:
    _require_admin(actor, org_id)
    filters = [ProcessingJob.organization_id == org_id]
    if status is not None:
        stalled = (
            and_(
                ProcessingJob.status == JobStatus.QUEUED,
                ProcessingJob.dispatched_at.is_(None),
                ProcessingJob.updated_at <= now - DISPATCH_GRACE,
            )
            | and_(
                ProcessingJob.status == JobStatus.QUEUED,
                ProcessingJob.updated_at <= now - QUEUE_GRACE,
            )
            | and_(
                ProcessingJob.status == JobStatus.PROCESSING,
                ProcessingJob.updated_at <= now - WORKER_LEASE,
            )
        )
        effective_status = case((stalled, JobStatus.FAILED), else_=ProcessingJob.status)
        filters.append(effective_status == status)
    total = await db.scalar(select(func.count()).select_from(ProcessingJob).where(*filters))
    jobs = await db.scalars(
        select(ProcessingJob)
        .where(*filters)
        .order_by(ProcessingJob.created_at.desc(), ProcessingJob.id.desc())
        .limit(limit)
        .offset(offset)
    )
    return list(jobs), total or 0


async def get_job(
    db: AsyncSession, *, actor: AuthContext, org_id: uuid.UUID, job_id: uuid.UUID
) -> ProcessingJob:
    _require_admin(actor, org_id)
    job = await db.scalar(
        select(ProcessingJob).where(
            ProcessingJob.id == job_id, ProcessingJob.organization_id == org_id
        )
    )
    if job is None:
        raise NotFoundError("Processing job not found.", code="JOB_NOT_FOUND")
    return job


async def _lock_job(
    db: AsyncSession, org_id: uuid.UUID, job_id: uuid.UUID
) -> tuple[Document, ProcessingJob] | None:
    # Use the same document lock as document deletion before reading or changing the job.
    document = await db.scalar(
        select(Document)
        .join(
            ProcessingJob,
            and_(
                ProcessingJob.document_id == Document.id,
                ProcessingJob.organization_id == Document.organization_id,
            ),
        )
        .where(
            Document.organization_id == org_id,
            Document.status != DocumentStatus.DELETED,
            ProcessingJob.id == job_id,
        )
        .with_for_update(of=Document)
        .execution_options(populate_existing=True)
    )
    if document is None:
        return None
    job = await db.get(ProcessingJob, job_id, populate_existing=True)
    return (document, job) if job is not None else None


def _mark_failed(document: Document, job: ProcessingJob, code: str) -> None:
    document.status = DocumentStatus.FAILED
    job.status = JobStatus.FAILED
    job.failure_code = code


def _mark_queued(document: Document, job: ProcessingJob) -> None:
    document.status = DocumentStatus.QUEUED
    job.status = JobStatus.QUEUED
    job.dispatched_at = None
    job.failure_code = None
    job.updated_at = utcnow()


async def dispatch_job(db: AsyncSession, delivery: Delivery, *, delay: int = 0) -> bool:
    headers = job_log_headers(delivery.job_id)
    context = {
        "job_id": str(delivery.job_id),
        "correlation_id": headers[JOB_CORRELATION_HEADER],
        "generation": delivery.generation,
    }
    try:
        await run_in_threadpool(
            celery_app.send_task,
            INGESTION_TASK,
            args=[
                str(delivery.organization_id),
                str(delivery.job_id),
                delivery.generation,
                delivery.attempts,
            ],
            countdown=delay,
            retry=False,
            headers=headers,
        )
        sent = True
        logger.info("ingestion_dispatched", **context)
    except (OperationalError, OSError, RedisError):
        sent = False
        logger.warning("ingestion_dispatch_failed", **context, failure_code="QUEUE_UNAVAILABLE")

    try:
        locked = await _lock_job(db, delivery.organization_id, delivery.job_id)
        if locked:
            document, job = locked
            if job.status == JobStatus.QUEUED and Delivery.from_job(job) == delivery:
                if sent:
                    job.dispatched_at = utcnow()
                else:
                    _mark_failed(document, job, "QUEUE_UNAVAILABLE")
        await db.commit()
    except SQLAlchemyError:
        # An unconfirmed handoff becomes eligible for an admin retry after the dispatch grace.
        await db.rollback()
        logger.warning(
            "ingestion_dispatch_unconfirmed", **context, failure_code="QUEUE_UNCONFIRMED"
        )
    return sent


async def requeue_job(
    db: AsyncSession,
    *,
    actor: AuthContext,
    org_id: uuid.UUID,
    job_id: uuid.UUID,
    reprocess: bool = False,
) -> bool:
    _require_admin(actor, org_id)
    locked = await _lock_job(db, org_id, job_id)
    if locked is None:
        raise NotFoundError("Processing job not found.", code="JOB_NOT_FOUND")
    document, job = locked
    reason = job_failure(job, utcnow())
    if reprocess:
        if job.status != JobStatus.SUCCEEDED:
            raise ConflictError("Only completed jobs can be reprocessed.", code="JOB_NOT_COMPLETE")
        await db.execute(
            delete(DocumentChunk).where(
                DocumentChunk.organization_id == org_id, DocumentChunk.document_id == document.id
            )
        )
    elif reason not in RETRYABLE_FAILURES:
        raise ConflictError("This job is not eligible for retry.", code="JOB_NOT_RETRYABLE")

    job.generation += 1
    job.attempts = 0
    _mark_queued(document, job)
    delivery = Delivery.from_job(job)
    await record_audit_event(
        db,
        event_type="document.reprocessed" if reprocess else "document.extraction_retried",
        organization_id=org_id,
        actor_user_id=actor.user_id,
        target_type="processing_job",
        target_id=str(job_id),
        metadata={"previous_failure": reason} if reason else None,
    )
    await db.commit()
    return await dispatch_job(db, delivery)


async def enqueue_existing_document(
    db: AsyncSession, *, actor: AuthContext, org_id: uuid.UUID, document_id: uuid.UUID
) -> uuid.UUID:
    _require_admin(actor, org_id)
    document = await db.scalar(
        select(Document)
        .where(
            Document.organization_id == org_id,
            Document.id == document_id,
            Document.status != DocumentStatus.DELETED,
        )
        .with_for_update()
    )
    if document is None:
        raise NotFoundError("Document not found.", code="DOCUMENT_NOT_FOUND")
    existing = await db.scalar(
        select(ProcessingJob.id).where(
            ProcessingJob.organization_id == org_id, ProcessingJob.document_id == document_id
        )
    )
    if existing is not None:
        await db.rollback()
        return existing
    if document.status != DocumentStatus.UPLOADED:
        raise ConflictError(
            "This document is not eligible for extraction.", code="DOCUMENT_NOT_QUEUEABLE"
        )
    document.status = DocumentStatus.QUEUED
    delivery = add_extraction_job(db, org_id=org_id, document_id=document_id)
    await db.commit()
    await dispatch_job(db, delivery)
    return delivery.job_id


async def discard_document_ingestion(
    db: AsyncSession, *, org_id: uuid.UUID, document_id: uuid.UUID
) -> None:
    await db.execute(
        delete(ExtractedPage).where(
            ExtractedPage.organization_id == org_id, ExtractedPage.document_id == document_id
        )
    )
    await db.execute(
        delete(ProcessingJob).where(
            ProcessingJob.organization_id == org_id, ProcessingJob.document_id == document_id
        )
    )


async def _finish_job(
    db: AsyncSession,
    claim: Delivery,
    *,
    pages: list[PageText],
    chunks: list[IndexedChunk],
    failure: str | None,
) -> str:
    locked = await _lock_job(db, claim.organization_id, claim.job_id)
    if locked is None:
        await db.rollback()
        return "superseded"
    document, job = locked
    if job.status != JobStatus.PROCESSING or Delivery.from_job(job) != claim:
        await db.rollback()
        return "superseded"

    retry = failure == "ORIGINAL_UNAVAILABLE" and job.attempts < MAX_ATTEMPTS
    if retry:
        _mark_queued(document, job)
    elif failure is not None:
        _mark_failed(document, job, failure)
    else:
        await db.execute(
            delete(ExtractedPage).where(
                ExtractedPage.organization_id == job.organization_id,
                ExtractedPage.document_id == job.document_id,
            )
        )
        db.add_all(
            ExtractedPage(
                organization_id=job.organization_id,
                document_id=job.document_id,
                position=position,
                page_number=page.page_number,
                text=page.text,
            )
            for position, page in enumerate(pages, start=1)
        )
        await db.flush()
        model, revision, dimensions = INDEX_PROFILE
        db.add_all(
            DocumentChunk(
                organization_id=job.organization_id,
                document_id=job.document_id,
                position=position,
                source_position=chunk.source.page_position,
                source_start=chunk.source.start,
                source_end=chunk.source.end,
                text=chunk.source.text,
                embedding=chunk.embedding,
                embedding_model=model,
                embedding_revision=revision,
                embedding_dimensions=dimensions,
            )
            for position, chunk in enumerate(chunks, start=1)
        )
        job.status = JobStatus.SUCCEEDED
        document.status = DocumentStatus.INDEXED

    await db.commit()
    if retry:
        sent = await dispatch_job(db, claim, delay=2**claim.attempts)
        return "retry_scheduled" if sent else "retry_dispatch_failed"
    return "failed" if failure is not None else "succeeded"


async def process_delivery(
    db: AsyncSession, delivery: Delivery, *, storage_path: Path | None = None,
    settings: Settings | None = None,
) -> int | None:
    locked = await _lock_job(db, delivery.organization_id, delivery.job_id)
    if locked is None:
        await db.rollback()
        return None
    document, job = locked
    if job.generation != delivery.generation:
        await db.rollback()
        return None

    if job.status == JobStatus.PROCESSING and job.attempts == delivery.attempts + 1:
        remaining = (ensure_utc(job.updated_at) + WORKER_LEASE - utcnow()).total_seconds()
        if remaining > 0:
            await db.rollback()
            return math.ceil(remaining)
        logger.warning(
            "ingestion_lease_expired",
            job_id=str(delivery.job_id),
            generation=delivery.generation,
            attempt=job.attempts,
            failure_code="WORKER_INTERRUPTED",
        )
        if job.attempts < MAX_ATTEMPTS:
            _mark_queued(document, job)
            replacement = Delivery.from_job(job)
            await db.commit()
            await dispatch_job(db, replacement)
        else:
            _mark_failed(document, job, "WORKER_INTERRUPTED")
            await db.commit()
        return None

    if job.status != JobStatus.QUEUED or job.attempts != delivery.attempts:
        await db.rollback()
        return None
    job.attempts += 1
    job.status = JobStatus.PROCESSING
    document.status = DocumentStatus.PROCESSING
    claim = Delivery.from_job(job)
    key, media_type = document.storage_key, document.content_type
    await db.commit()
    started = perf_counter()
    context = {
        "job_id": str(claim.job_id),
        "generation": claim.generation,
        "attempt": claim.attempts,
        "correlation_id": job_log_headers(claim.job_id)[JOB_CORRELATION_HEADER],
    }
    logger.info("ingestion_processing_started", **context)

    pages: list[PageText] = []
    chunks: list[IndexedChunk] = []
    failure = None
    outcome = "interrupted"
    error_type = None
    try:
        try:
            if key is None or media_type is None:
                raise ExtractionError("INVALID_ORIGINAL")
            settings = settings or get_settings()
            storage = (
                LocalOriginalFileStorage(storage_path) if storage_path is not None
                else original_storage(settings)
            )
            with await storage.open(key) as document_file:
                pages = extract_text(document_file, media_type)
            chunks = build_index(
                pages,
                provider=get_embedding_provider(),
                size=settings.chunk_size_tokens,
                overlap=settings.chunk_overlap_tokens,
            )
        except (ExtractionError, IndexingError) as exc:
            failure = exc.code
        except OSError:
            failure = "ORIGINAL_UNAVAILABLE"
        except SoftTimeLimitExceeded:
            failure = "PROCESSING_TIMEOUT"
        outcome = await _finish_job(db, claim, pages=pages, chunks=chunks, failure=failure)
    except Exception as exc:
        error_type = type(exc).__name__
        raise
    finally:
        logger.info(
            "ingestion_processing_finished",
            **context,
            outcome=outcome,
            duration_ms=round((perf_counter() - started) * 1000, 2),
            failure_code=failure,
            error_type=error_type,
        )
    return None
