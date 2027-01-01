from __future__ import annotations

import uuid
from datetime import timedelta
from hashlib import sha256
from typing import Any

from kombu.exceptions import OperationalError
from sqlalchemy import Select, and_, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from app.core.config import EMBEDDING_DIMENSIONS, EMBEDDING_MODEL, EMBEDDING_REVISION, get_settings
from app.core.errors import ConflictError, DependencyUnavailableError, ForbiddenError, NotFoundError
from app.core.logging import get_logger, job_log_headers
from app.db.base import utcnow
from app.modules.auth.service import AuthContext, ensure_utc
from app.modules.evaluation.dataset import (
    CONFIG_VERSION,
    DATASET_DIGEST,
    DATASET_VERSION,
    DOCUMENTS,
    QUESTIONS,
    STRATEGIES,
)
from app.modules.evaluation.models import EvaluationResult, EvaluationRun
from app.modules.knowledge.gemini import MODEL as GEMINI_MODEL
from app.modules.knowledge.model import SYSTEM_PROMPT
from app.modules.organizations.models import Organization
from app.modules.users.models import User
from app.worker.celery_app import EVALUATION_TASK, celery_app

QUEUE_TIMEOUT = timedelta(hours=24)
HEARTBEAT_TIMEOUT = timedelta(minutes=5)
COST_METHOD = "Local Ollama provider fee: USD 0. Hardware and electricity are excluded."
logger = get_logger(__name__)


async def evaluation_admin_is_active(
    db: AsyncSession, user_id: uuid.UUID, org_id: uuid.UUID
) -> bool:
    return await db.scalar(
        select(User.id).where(
            User.id == user_id,
            User.is_active.is_(True),
            User.is_super_admin.is_(True),
            select(Organization.id).where(
                Organization.id == org_id, Organization.is_active.is_(True)
            ).exists(),
        )
    ) is not None


async def require_evaluation_admin(db: AsyncSession, actor: AuthContext, org_id: uuid.UUID) -> None:
    if not actor.is_super_admin:
        raise ForbiddenError("Platform Super Admin access required.", code="SUPER_ADMIN_REQUIRED")
    organization = await db.get(Organization, org_id)
    if organization is None or not organization.is_active:
        raise NotFoundError("Active organization not found.", code="ORG_NOT_FOUND")


def effective_state(run: EvaluationRun) -> tuple[str, str | None]:
    elapsed = utcnow() - ensure_utc(run.updated_at)
    if run.status == "queued" and elapsed > QUEUE_TIMEOUT:
        return "failed", "EVALUATION_NOT_STARTED"
    if run.status == "running" and elapsed > HEARTBEAT_TIMEOUT:
        return "failed", "EVALUATION_INTERRUPTED"
    return run.status, run.failure_code


def _configuration(cutoffs: list[int]) -> dict[str, Any]:
    settings = get_settings()
    uses_gemini = settings.generation_provider == "gemini"
    generation = (
        {"model": GEMINI_MODEL, "provider": "gemini", "max_output_tokens": 1024}
        if uses_gemini else
        {"model": settings.ollama_model, "temperature": 0, "num_ctx": 8192, "num_predict": 80}
    )
    return {
        "dataset_digest": DATASET_DIGEST,
        "document_count": len(DOCUMENTS),
        "question_count": len(QUESTIONS),
        "strategies": {
            name: {"chunk_size": size, "overlap": overlap}
            for name, (size, overlap) in STRATEGIES.items()
        },
        "cutoffs": cutoffs,
        "retrieval": "hybrid",
        "concurrency": 1,
        "embedding": {
            "model": EMBEDDING_MODEL,
            "revision": EMBEDDING_REVISION,
            "dimensions": EMBEDDING_DIMENSIONS,
            "device": "cpu",
        },
        "generation": {
            **generation,
            "prompt_digest": sha256(SYSTEM_PROMPT.encode()).hexdigest(),
        },
        "cost_method": "Gemini billing is not reported by the generation API." if uses_gemini
        else COST_METHOD,
        "scoring": "Exact labeled answer points and verification of every cited source range",
    }


def publish_run(org_id: uuid.UUID, run_id: uuid.UUID) -> None:
    celery_app.send_task(
        EVALUATION_TASK,
        args=[str(org_id), str(run_id)],
        retry=False,
        headers=job_log_headers(run_id),
    )


async def queue_comparison(
    db: AsyncSession, *, actor: AuthContext, org_id: uuid.UUID, cutoffs: list[int]
) -> uuid.UUID:
    await require_evaluation_admin(db, actor, org_id)
    now = utcnow()
    await db.execute(
        update(EvaluationRun)
        .where(
            EvaluationRun.organization_id == org_id,
            or_(
                and_(
                    EvaluationRun.status == "queued", EvaluationRun.updated_at < now - QUEUE_TIMEOUT
                ),
                and_(
                    EvaluationRun.status == "running",
                    EvaluationRun.updated_at < now - HEARTBEAT_TIMEOUT,
                ),
            ),
        )
        .values(status="failed", failure_code="EVALUATION_INTERRUPTED")
    )
    run = EvaluationRun(
        id=uuid.uuid4(),
        organization_id=org_id,
        requested_by=actor.user_id,
        requester_session_id=actor.session_id,
        dataset_version=DATASET_VERSION,
        config_version=CONFIG_VERSION,
        configuration=_configuration(cutoffs),
        status="queued",
    )
    db.add(run)
    try:
        await db.flush()
        db.add_all(
            EvaluationResult(
                organization_id=org_id,
                run_id=run.id,
                strategy=strategy,
                question_id=question.id,
                status="pending",
            )
            for strategy in STRATEGIES
            for question in QUESTIONS
        )
        await db.commit()
    except IntegrityError:
        await db.rollback()
        active = await db.scalar(
            select(EvaluationRun.id).where(
                EvaluationRun.organization_id == org_id,
                EvaluationRun.status.in_(("queued", "running")),
            )
        )
        if active is not None:
            raise ConflictError(
                "An evaluation is already active.", code="EVALUATION_ALREADY_ACTIVE"
            ) from None
        raise DependencyUnavailableError(
            "The evaluation could not be stored.", code="EVALUATION_STORAGE_UNAVAILABLE"
        ) from None
    try:
        await run_in_threadpool(publish_run, org_id, run.id)
        logger.info("evaluation_dispatched", job_id=str(run.id))
    except (OSError, OperationalError):
        logger.warning(
            "evaluation_dispatch_failed", job_id=str(run.id), failure_code="QUEUE_UNAVAILABLE"
        )
        await db.execute(
            update(EvaluationRun)
            .where(
                EvaluationRun.organization_id == org_id,
                EvaluationRun.id == run.id,
                EvaluationRun.status == "queued",
            )
            .values(status="failed", failure_code="QUEUE_UNAVAILABLE")
        )
        await db.commit()
    return run.id


def organization_runs(org_id: uuid.UUID) -> Select[EvaluationRun]:
    return select(EvaluationRun).where(EvaluationRun.organization_id == org_id)
