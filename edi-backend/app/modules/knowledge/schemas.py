from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, StringConstraints


class QuestionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=512)]


class Citation(BaseModel):
    document_id: uuid.UUID
    filename: str | None
    chunk_position: int
    source_position: int
    page_number: int | None
    source_start: int
    source_end: int
    quote: str


class QuestionResponse(BaseModel):
    status: Literal["answered", "insufficient_evidence"]
    answer_type: Literal["ai_selected_evidence"] = "ai_selected_evidence"
    answer: str
    citations: list[Citation]


class ConversationSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    created_at: datetime


class ConversationList(BaseModel):
    items: list[ConversationSummary]
    limit: int
    offset: int


class SavedTurn(BaseModel):
    id: uuid.UUID
    question: str
    created_at: datetime
    response: QuestionResponse | None


class ConversationHistory(ConversationSummary):
    items: list[SavedTurn]
    limit: int
    offset: int
