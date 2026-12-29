from __future__ import annotations

import asyncio
import uuid
from pathlib import Path

from celery import Celery, Task
from sqlalchemy.exc import SQLAlchemyError

from app.core.config import get_settings
from app.core.logging import correlation_id_ctx
from app.db.session import dispose_engine, get_engine, get_session_factory

INGESTION_TASK = "ingestion.process_document"
EVALUATION_TASK = "evaluation.run_comparison"
WORKER_TIME_LIMIT = 120

settings = get_settings()

celery_app = Celery(
    "edi_worker",
    broker=settings.celery_broker_url,
    backend=settings.celery_result_backend,
)

celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="UTC",
    enable_utc=True,
    task_track_started=True,
    task_acks_late=True,
    worker_prefetch_multiplier=1,
    broker_connection_timeout=3,
    broker_transport_options={"socket_connect_timeout": 2, "socket_timeout": 3},
)


@celery_app.task(name="system.ping")
def ping() -> dict[str, str]:
    """Smoke-test task verifying broker/worker wiring."""
    return {"status": "pong"}


@celery_app.task(
    name=INGESTION_TASK,
    bind=True,
    ignore_result=True,
    reject_on_worker_lost=True,
    soft_time_limit=WORKER_TIME_LIMIT - 10,
    time_limit=WORKER_TIME_LIMIT,
)
def process_document(
    task: Task, organization_id: str, job_id: str, generation: int, attempts: int
) -> None:
    from app.modules.ingestion.service import Delivery, process_delivery

    delivery = Delivery(uuid.UUID(organization_id), uuid.UUID(job_id), generation, attempts)

    async def run() -> int | None:
        try:
            async with get_session_factory()() as session:
                return await process_delivery(
                    session, delivery, storage_path=Path(get_settings().local_storage_path)
                )
        finally:
            await dispose_engine()

    correlation = correlation_id_ctx.set(job_id)
    try:
        delay = asyncio.run(run())
    except SQLAlchemyError:
        # Keep broker-side database outage retries bounded. A stale job is recoverable by admins.
        raise task.retry(countdown=5, max_retries=3) from None
    finally:
        correlation_id_ctx.reset(correlation)
    if delay is not None:
        raise task.retry(countdown=delay, max_retries=3)


@celery_app.task(name=EVALUATION_TASK, ignore_result=True)
def run_evaluation(organization_id: str, run_id: str) -> None:
    from app.modules.evaluation.runner import BenchmarkModel, execute_comparison

    async def run() -> None:
        try:
            async with get_session_factory()() as session:
                await execute_comparison(
                    session,
                    get_engine(),
                    org_id=uuid.UUID(organization_id),
                    run_id=uuid.UUID(run_id),
                    model=BenchmarkModel(settings.ollama_base_url, settings.ollama_model),
                )
        finally:
            await dispose_engine()

    correlation = correlation_id_ctx.set(run_id)
    try:
        asyncio.run(run())
    finally:
        correlation_id_ctx.reset(correlation)
