from __future__ import annotations

import os
import platform
import uuid
from contextlib import suppress
from dataclasses import asdict
from time import perf_counter, process_time
from typing import Any

import httpx
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.core.errors import AppError, DependencyUnavailableError, ForbiddenError
from app.core.logging import get_logger
from app.db.base import utcnow
from app.modules.auth.service import build_auth_context
from app.modules.evaluation.corpus import index_corpus
from app.modules.evaluation.dataset import (
    CONFIG_VERSION,
    DATASET_DIGEST,
    DOCUMENTS,
    QUESTIONS,
    STRATEGIES,
)
from app.modules.evaluation.metrics import score_case
from app.modules.evaluation.models import EvaluationResult, EvaluationRun
from app.modules.evaluation.service import evaluation_admin_is_active, organization_runs
from app.modules.knowledge.gemini import GeminiAnswerModel
from app.modules.knowledge.model import GenerationUsage, OllamaAnswerModel
from app.modules.knowledge.service import EVIDENCE_LIMIT, answer_from_hits
from app.modules.organizations.models import OrganizationMembership
from app.modules.retrieval.schemas import SearchRequest
from app.modules.retrieval.service import search_documents
from app.modules.users.models import User

logger = get_logger(__name__)


class BenchmarkModel(OllamaAnswerModel):
    async def _model_record(self, path: str) -> dict[str, Any] | None:
        try:
            async with httpx.AsyncClient(
                base_url=self.base_url, timeout=5, trust_env=False
            ) as client:
                response = await client.get(path)
                response.raise_for_status()
            return next(
                (row for row in response.json()["models"] if row["name"] == self.model), None
            )
        except (httpx.HTTPError, KeyError, TypeError, ValueError):
            raise DependencyUnavailableError(
                "The local benchmark model is unavailable.", code="ANSWER_MODEL_UNAVAILABLE"
            ) from None

    async def describe(self) -> dict[str, Any]:
        model = await self._model_record("/api/tags")
        if not model or not model.get("digest"):
            raise DependencyUnavailableError(
                "The local benchmark model is unavailable.", code="ANSWER_MODEL_UNAVAILABLE"
            )
        return {
            "digest": model["digest"],
            "quantization": model.get("details", {}).get("quantization_level"),
            "model_file_bytes": model.get("size"),
        }

    async def loaded_memory(self) -> dict[str, Any]:
        with suppress(DependencyUnavailableError):
            model = await self._model_record("/api/ps")
            if model:
                return {
                    "loaded_model_bytes": model.get("size"),
                    "vram_bytes": model.get("size_vram"),
                }
        return {}


class GeminiBenchmarkModel(GeminiAnswerModel):
    async def describe(self) -> dict[str, Any]:
        return {"model": self.model, "provider": "gemini"}

    async def loaded_memory(self) -> dict[str, Any]:
        return {}


async def _finish(
    db: AsyncSession, org_id: uuid.UUID, run_id: uuid.UUID, failure: str | None = None
) -> None:
    await db.execute(
        update(EvaluationRun)
        .where(
            EvaluationRun.organization_id == org_id,
            EvaluationRun.id == run_id,
            EvaluationRun.status == "running",
        )
        .values(status="failed" if failure else "completed", failure_code=failure)
    )
    await db.commit()


async def execute_comparison(
    db: AsyncSession,
    engine: AsyncEngine,
    *,
    org_id: uuid.UUID,
    run_id: uuid.UUID,
    model: BenchmarkModel | GeminiBenchmarkModel,
) -> None:
    claimed = await db.scalar(
        update(EvaluationRun)
        .where(
            EvaluationRun.organization_id == org_id,
            EvaluationRun.id == run_id,
            EvaluationRun.status == "queued",
        )
        .values(status="running")
        .returning(EvaluationRun.id)
    )
    await db.commit()
    if claimed is None:
        return

    try:
        run = (await db.scalars(organization_runs(org_id).where(EvaluationRun.id == run_id))).one()
        if (
            run.config_version != CONFIG_VERSION
            or run.configuration["dataset_digest"] != DATASET_DIGEST
            or run.configuration["generation"]["model"] != model.model
        ):
            await _finish(db, org_id, run_id, "EVALUATION_VERSION_CHANGED")
            return
        requester, session_id = run.requested_by, run.requester_session_id
        if not await evaluation_admin_is_active(db, requester, org_id):
            raise ForbiddenError(code="SUPER_ADMIN_REQUIRED")
        configuration = dict(run.configuration)
        await db.rollback()
        model_details = await model.describe()
        configuration["generation"] = {**configuration["generation"], **model_details}
        configuration["runner"] = {
            "platform": platform.platform(),
            "logical_cpus": os.cpu_count(),
            "python": platform.python_version(),
            "question_concurrency": 1,
            "warmup_questions": 0,
            "timing_method": "Wall-clock time per question, excluding corpus indexing and scoring.",
        }
        await db.execute(
            update(EvaluationRun)
            .where(EvaluationRun.id == run_id)
            .values(configuration=configuration)
        )
        await db.commit()

        completed_cases = 0
        for strategy, (size, overlap) in STRATEGIES.items():
            async with engine.connect() as connection:
                transaction = await connection.begin()
                try:
                    async with AsyncSession(
                        bind=connection,
                        expire_on_commit=False,
                        join_transaction_mode="create_savepoint",
                    ) as corpus_db:
                        reader = User(
                            id=uuid.uuid4(),
                            full_name="Synthetic benchmark reader",
                            email=f"benchmark-reader-{uuid.uuid4().hex}@example.invalid",
                            password_hash="unusable",
                        )
                        corpus_db.add(
                            OrganizationMembership(
                                organization_id=org_id, user=reader, role="employee"
                            )
                        )
                        await corpus_db.flush()
                        labels, chunk_count = await index_corpus(
                            corpus_db,
                            org_id=org_id,
                            user_id=reader.id,
                            documents=DOCUMENTS,
                            size=size,
                            overlap=overlap,
                        )
                        actor = await build_auth_context(
                            corpus_db, user=reader, session_id=session_id, active_org_id=org_id
                        )
                        configuration["strategies"][strategy]["indexed_chunks"] = chunk_count
                        await db.execute(
                            update(EvaluationRun)
                            .where(EvaluationRun.id == run_id)
                            .values(configuration=configuration)
                        )
                        await db.commit()
                        allowed = frozenset(labels)
                        restricted = {document.id for document in DOCUMENTS if document.restricted}
                        for question in QUESTIONS:
                            if not await evaluation_admin_is_active(db, requester, org_id):
                                raise ForbiddenError(code="SUPER_ADMIN_REQUIRED")
                            await db.rollback()
                            started, cpu_started = perf_counter(), process_time()
                            timings: dict[str, float] = {}
                            try:
                                hits = await search_documents(
                                    corpus_db,
                                    actor=actor,
                                    org_id=org_id,
                                    document_ids=allowed,
                                    timings=timings,
                                    request=SearchRequest(
                                        query=question.question, limit=EVIDENCE_LIMIT
                                    ),
                                )
                                if any(
                                    hit.document_id not in allowed
                                    or labels[hit.document_id] in restricted
                                    for hit in hits
                                ):
                                    raise ForbiddenError(code="EVALUATION_SOURCE_SCOPE_VIOLATION")
                                retrieved_at = perf_counter()
                                model.usage = GenerationUsage()
                                answer = await answer_from_hits(
                                    corpus_db,
                                    actor=actor,
                                    org_id=org_id,
                                    question=question.question,
                                    model=model,
                                    hits=hits,
                                    timings=timings,
                                )
                                answered_at, cpu_finished = perf_counter(), process_time()
                                result = {
                                    **score_case(
                                        question,
                                        hits,
                                        answer.response,
                                        labels,
                                        configuration["cutoffs"],
                                    ),
                                    **asdict(model.usage),
                                    **timings,
                                    "latency_ms": (answered_at - started) * 1000,
                                    "retrieval_ms": (retrieved_at - started) * 1000,
                                    "answer_stage_ms": (answered_at - retrieved_at) * 1000,
                                    "runner_cpu_ms": (cpu_finished - cpu_started) * 1000,
                                    "provider_cost_usd": (
                                        None if isinstance(model, GeminiBenchmarkModel) else 0.0
                                    ),
                                    "retrieved": [
                                        {
                                            "document": labels.get(hit.document_id),
                                            "page": hit.page_number,
                                            "start": hit.source_start,
                                            "end": hit.source_end,
                                        }
                                        for hit in hits
                                    ],
                                    "answer": answer.response.answer,
                                    "citations": [
                                        {
                                            "document": labels.get(c.document_id),
                                            "page": c.page_number,
                                            "start": c.source_start,
                                            "end": c.source_end,
                                            "quote": c.quote,
                                        }
                                        for c in answer.response.citations
                                    ],
                                }
                                case_status = "completed"
                            except AppError as exc:
                                case_status = "failed"
                                result = {
                                    **timings,
                                    "failure_code": exc.code,
                                    "latency_ms": (perf_counter() - started) * 1000,
                                }
                            finally:
                                await corpus_db.rollback()
                            still_running = await db.scalar(
                                update(EvaluationRun)
                                .where(
                                    EvaluationRun.id == run_id,
                                    EvaluationRun.organization_id == org_id,
                                    EvaluationRun.status == "running",
                                )
                                .values(updated_at=utcnow())
                                .returning(EvaluationRun.id)
                            )
                            if still_running is None:
                                await db.rollback()
                                return
                            await db.execute(
                                update(EvaluationResult)
                                .where(
                                    EvaluationResult.organization_id == org_id,
                                    EvaluationResult.run_id == run_id,
                                    EvaluationResult.strategy == strategy,
                                    EvaluationResult.question_id == question.id,
                                )
                                .values(status=case_status, result=result)
                            )
                            await db.commit()
                            completed_cases += case_status == "completed"
                finally:
                    await transaction.rollback()

        configuration["generation"].update(await model.loaded_memory())
        await db.execute(
            update(EvaluationRun)
            .where(EvaluationRun.id == run_id)
            .values(configuration=configuration)
        )
        await _finish(db, org_id, run_id, None if completed_cases else "NO_CASES_COMPLETED")
    except AppError as exc:
        await db.rollback()
        await _finish(db, org_id, run_id, exc.code)
    except Exception as exc:
        logger.error("evaluation_run_failed", run_id=str(run_id), error_type=type(exc).__name__)
        await db.rollback()
        await _finish(db, org_id, run_id, "EVALUATION_FAILED")
