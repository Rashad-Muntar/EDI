from __future__ import annotations

import asyncio
import uuid

from celery import Celery, Task, signals
from sqlalchemy.exc import SQLAlchemyError

from app.core.config import get_settings
from app.core.logging import configure_logging, get_logger, job_log_context
from app.db.session import dispose_engine, get_engine, get_session_factory

INGESTION_TASK = "ingestion.process_document"
EVALUATION_TASK = "evaluation.run_comparison"
WORKER_TIME_LIMIT = 120

settings = get_settings()
logger = get_logger(__name__)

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


@signals.setup_logging.connect
def configure_worker_logging(**_kwargs: object) -> None:
    configure_logging(settings.log_level)
    if celery_app.conf.worker_redirect_stdouts:
        celery_app.log.redirect_stdouts(celery_app.conf.worker_redirect_stdouts_level)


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
                return await process_delivery(session, delivery, settings=get_settings())
        finally:
            await dispose_engine()

    with job_log_context(delivery.job_id, task.request.headers):
        try:
            delay = asyncio.run(run())
        except SQLAlchemyError as exc:
            logger.warning(
                "ingestion_worker_retry",
                failure_code="DATABASE_UNAVAILABLE",
                error_type=type(exc).__name__,
                generation=generation,
            )
            # Keep broker-side database outage retries bounded.
            raise task.retry(countdown=5, max_retries=3) from None
        if delay is not None:
            raise task.retry(countdown=delay, max_retries=3)


@celery_app.task(name=EVALUATION_TASK, bind=True, ignore_result=True)
def run_evaluation(task: Task, organization_id: str, run_id: str) -> None:
    from app.modules.evaluation.runner import (
        BenchmarkModel,
        GeminiBenchmarkModel,
        execute_comparison,
    )

    model: BenchmarkModel | GeminiBenchmarkModel
    if settings.generation_provider == "gemini":
        if not settings.gemini_api_key or not settings.gemini_api_key.get_secret_value().strip():
            raise RuntimeError("Set GEMINI_API_KEY for the Gemini evaluation worker.")
        model = GeminiBenchmarkModel(settings.gemini_api_key)
    else:
        model = BenchmarkModel(settings.ollama_base_url, settings.ollama_model)

    async def run() -> None:
        try:
            async with get_session_factory()() as session:
                await execute_comparison(
                    session,
                    get_engine(),
                    org_id=uuid.UUID(organization_id),
                    run_id=uuid.UUID(run_id),
                    model=model,
                )
        finally:
            await dispose_engine()

    with job_log_context(uuid.UUID(run_id), task.request.headers):
        asyncio.run(run())
