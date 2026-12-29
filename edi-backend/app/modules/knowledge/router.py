from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.db.session import get_db
from app.modules.auth.deps import get_current_auth_context
from app.modules.auth.service import AuthContext
from app.modules.knowledge.model import AnswerModel, OllamaAnswerModel
from app.modules.knowledge.schemas import QuestionRequest, QuestionResponse
from app.modules.knowledge.service import answer_question

router = APIRouter(prefix="/organizations/{org_id}", tags=["questions"])


def get_answer_model(settings: Settings = Depends(get_settings)) -> AnswerModel:
    return OllamaAnswerModel(settings.ollama_base_url, settings.ollama_model)


@router.post("/questions", response_model=QuestionResponse)
async def ask_question(
    org_id: uuid.UUID,
    payload: QuestionRequest,
    actor: AuthContext = Depends(get_current_auth_context),
    db: AsyncSession = Depends(get_db),
    model: AnswerModel = Depends(get_answer_model),
) -> QuestionResponse:
    return await answer_question(
        db, actor=actor, org_id=org_id, question=payload.question, model=model
    )
