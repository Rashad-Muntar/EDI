from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints


class SearchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1024)]
    mode: Literal["keyword", "semantic", "hybrid"] = "hybrid"
    limit: int = Field(default=10, ge=1, le=50)


class SearchHit(BaseModel):
    document_id: uuid.UUID
    filename: str | None
    chunk_position: int
    source_position: int
    page_number: int | None
    source_start: int
    source_end: int
    passage: str
    document_updated_at: datetime = Field(exclude=True)


class SearchResponse(BaseModel):
    items: list[SearchHit]
