from __future__ import annotations

import uuid
from dataclasses import asdict
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import NotFoundError
from app.db.session import get_db
from app.modules.auth.deps import get_current_auth_context
from app.modules.auth.service import AuthContext
from app.modules.evaluation.dataset import DATASET_DIGEST, DATASET_VERSION, DOCUMENTS, QUESTIONS
from app.modules.evaluation.metrics import summarize
from app.modules.evaluation.models import EvaluationResult, EvaluationRun
from app.modules.evaluation.playground import PlaygroundResult, ask_playground, example_prompts
from app.modules.evaluation.service import (
    effective_state,
    organization_runs,
    queue_comparison,
    require_evaluation_admin,
)
from app.modules.knowledge.model import AnswerModel
from app.modules.knowledge.router import get_answer_model
from app.modules.knowledge.schemas import QuestionRequest
from app.modules.knowledge.service import EVIDENCE_LIMIT

router = APIRouter(prefix="/organizations/{org_id}/evaluations", tags=["evaluations"])


class EvaluationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    cutoffs: list[int] = Field(
        default_factory=lambda: [1, 2, 4], min_length=1, max_length=EVIDENCE_LIMIT
    )

    @field_validator("cutoffs")
    @classmethod
    def validate_cutoffs(cls, cutoffs: list[int]) -> list[int]:
        if len(set(cutoffs)) != len(cutoffs) or any(not 1 <= k <= EVIDENCE_LIMIT for k in cutoffs):
            raise ValueError(f"Cutoffs must be distinct and between 1 and {EVIDENCE_LIMIT}.")
        return sorted(cutoffs)


class EvaluationRunResponse(BaseModel):
    id: uuid.UUID
    status: str
    failure_code: str | None
    dataset_version: str
    config_version: str
    configuration: dict[str, Any]
    created_at: datetime

    @classmethod
    def from_run(cls, run: EvaluationRun) -> EvaluationRunResponse:
        status, failure = effective_state(run)
        return cls(
            id=run.id,
            status=status,
            failure_code=failure,
            dataset_version=run.dataset_version,
            config_version=run.config_version,
            configuration=run.configuration,
            created_at=run.created_at,
        )


class EvaluationCaseResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    strategy: str
    question_id: str
    status: str
    result: dict[str, Any] | None


class EvaluationDetail(EvaluationRunResponse):
    summaries: dict[str, Any]
    cases: list[EvaluationCaseResponse]


class QueuedEvaluation(BaseModel):
    id: uuid.UUID


@router.get("/playground")
async def playground_prompts(
    org_id: uuid.UUID,
    actor: AuthContext = Depends(get_current_auth_context),
    db: AsyncSession = Depends(get_db),
) -> list[str]:
    await require_evaluation_admin(db, actor, org_id)
    return example_prompts()


@router.post("/playground")
async def playground_question(
    org_id: uuid.UUID,
    request: QuestionRequest,
    actor: AuthContext = Depends(get_current_auth_context),
    db: AsyncSession = Depends(get_db),
    model: AnswerModel = Depends(get_answer_model),
) -> PlaygroundResult:
    return await ask_playground(
        db, actor=actor, org_id=org_id, question=request.question, model=model
    )


@router.get("/dataset")
async def dataset(
    org_id: uuid.UUID,
    actor: AuthContext = Depends(get_current_auth_context),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    await require_evaluation_admin(db, actor, org_id)
    review_sample: dict[str, str] = {}
    for question in QUESTIONS:
        review_sample.setdefault(question.category, question.id)
    return {
        "version": DATASET_VERSION,
        "digest": DATASET_DIGEST,
        "documents": [asdict(document) for document in DOCUMENTS],
        "questions": [
            {**asdict(question), "expected": "answer" if question.supporting else "abstain"}
            for question in QUESTIONS
        ],
        "human_review": {"status": "pending", "sample": list(review_sample.values())},
    }


@router.post("/runs", status_code=202)
async def start_run(
    org_id: uuid.UUID,
    request: EvaluationRequest,
    actor: AuthContext = Depends(get_current_auth_context),
    db: AsyncSession = Depends(get_db),
) -> QueuedEvaluation:
    return QueuedEvaluation(
        id=await queue_comparison(db, actor=actor, org_id=org_id, cutoffs=request.cutoffs)
    )


@router.get("/runs")
async def runs(
    org_id: uuid.UUID,
    limit: int = Query(20, ge=1, le=50),
    offset: int = Query(0, ge=0),
    actor: AuthContext = Depends(get_current_auth_context),
    db: AsyncSession = Depends(get_db),
) -> list[EvaluationRunResponse]:
    await require_evaluation_admin(db, actor, org_id)
    results = await db.scalars(
        organization_runs(org_id)
        .order_by(EvaluationRun.created_at.desc(), EvaluationRun.id.desc())
        .limit(limit)
        .offset(offset)
    )
    return [EvaluationRunResponse.from_run(run) for run in results]


@router.get("/runs/{run_id}")
async def run_detail(
    org_id: uuid.UUID,
    run_id: uuid.UUID,
    actor: AuthContext = Depends(get_current_auth_context),
    db: AsyncSession = Depends(get_db),
) -> EvaluationDetail:
    await require_evaluation_admin(db, actor, org_id)
    run = await db.scalar(organization_runs(org_id).where(EvaluationRun.id == run_id))
    if run is None:
        raise NotFoundError("Evaluation run not found.", code="EVALUATION_NOT_FOUND")
    cases = (
        await db.scalars(
            select(EvaluationResult)
            .where(
                EvaluationResult.organization_id == org_id,
                EvaluationResult.run_id == run_id,
            )
            .order_by(EvaluationResult.strategy, EvaluationResult.question_id)
        )
    ).all()
    summaries = {}
    for strategy in run.configuration["strategies"]:
        selected = [case for case in cases if case.strategy == strategy]
        completed = [
            case.result
            for case in selected
            if case.status == "completed" and case.result is not None
        ]
        summaries[strategy] = {
            **summarize(completed, run.configuration["cutoffs"]),
            "completed": len(completed),
            "failed": sum(case.status == "failed" for case in selected),
            "pending": sum(case.status == "pending" for case in selected),
        }
    return EvaluationDetail(
        **EvaluationRunResponse.from_run(run).model_dump(),
        summaries=summaries,
        cases=[EvaluationCaseResponse.model_validate(case) for case in cases],
    )
