from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.errors import DependencyUnavailableError
from app.db.session import get_db
from app.modules.auth.deps import get_current_auth_context
from app.modules.auth.service import AuthContext
from app.modules.knowledge.gemini import GeminiAnswerModel
from app.modules.knowledge.history import (
    conversation_history,
    create_conversation,
    list_conversations,
    save_question,
)
from app.modules.knowledge.model import AnswerModel, OllamaAnswerModel
from app.modules.knowledge.schemas import (
    ConversationHistory,
    ConversationList,
    ConversationSummary,
    QuestionRequest,
    QuestionResponse,
    SavedTurn,
)
from app.modules.knowledge.service import answer_question

router = APIRouter(prefix="/organizations/{org_id}", tags=["questions"])


def get_answer_model(settings: Settings = Depends(get_settings)) -> AnswerModel:
    if settings.generation_provider == "gemini":
        if not settings.gemini_api_key or not settings.gemini_api_key.get_secret_value().strip():
            raise DependencyUnavailableError(
                "Gemini generation is not configured.", code="ANSWER_MODEL_UNAVAILABLE"
            )
        return GeminiAnswerModel(settings.gemini_api_key)
    return OllamaAnswerModel(settings.ollama_base_url, settings.ollama_model)


@router.post("/questions", response_model=QuestionResponse)
async def ask_question(
    org_id: uuid.UUID,
    payload: QuestionRequest,
    actor: AuthContext = Depends(get_current_auth_context),
    db: AsyncSession = Depends(get_db),
    model: AnswerModel = Depends(get_answer_model),
) -> QuestionResponse:
    generated = await answer_question(
        db, actor=actor, org_id=org_id, question=payload.question, model=model
    )
    return generated.response


@router.post("/conversations", status_code=201)
async def new_conversation(
    org_id: uuid.UUID,
    actor: AuthContext = Depends(get_current_auth_context),
    db: AsyncSession = Depends(get_db),
) -> ConversationSummary:
    return await create_conversation(db, actor=actor, org_id=org_id)


@router.get("/conversations")
async def conversations(
    org_id: uuid.UUID,
    limit: int = Query(default=20, ge=1, le=50),
    offset: int = Query(default=0, ge=0),
    actor: AuthContext = Depends(get_current_auth_context),
    db: AsyncSession = Depends(get_db),
) -> ConversationList:
    return await list_conversations(db, actor=actor, org_id=org_id, limit=limit, offset=offset)


@router.get("/conversations/{conversation_id}")
async def history(
    org_id: uuid.UUID,
    conversation_id: uuid.UUID,
    limit: int = Query(default=20, ge=1, le=50),
    offset: int = Query(default=0, ge=0),
    actor: AuthContext = Depends(get_current_auth_context),
    db: AsyncSession = Depends(get_db),
) -> ConversationHistory:
    return await conversation_history(
        db, actor=actor, org_id=org_id, conversation_id=conversation_id, limit=limit, offset=offset
    )


@router.post("/conversations/{conversation_id}/questions", status_code=201)
async def ask_saved_question(
    org_id: uuid.UUID,
    conversation_id: uuid.UUID,
    payload: QuestionRequest,
    actor: AuthContext = Depends(get_current_auth_context),
    db: AsyncSession = Depends(get_db),
    model: AnswerModel = Depends(get_answer_model),
) -> SavedTurn:
    return await save_question(
        db,
        actor=actor,
        org_id=org_id,
        conversation_id=conversation_id,
        question=payload.question,
        model=model,
    )
