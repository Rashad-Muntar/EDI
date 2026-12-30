from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.modules.auth.deps import get_current_auth_context
from app.modules.auth.service import AuthContext
from app.modules.retrieval.schemas import SearchRequest, SearchResponse
from app.modules.retrieval.service import search_documents

router = APIRouter(prefix="/organizations/{org_id}", tags=["search"])


@router.post("/search", response_model=SearchResponse)
async def search(
    org_id: uuid.UUID,
    payload: SearchRequest,
    actor: AuthContext = Depends(get_current_auth_context),
    db: AsyncSession = Depends(get_db),
) -> SearchResponse:
    hits = await search_documents(db, actor=actor, org_id=org_id, request=payload)
    return SearchResponse(items=hits)
