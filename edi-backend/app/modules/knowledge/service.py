from __future__ import annotations

import json
import re
import uuid
from itertools import islice
from time import perf_counter

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import get_logger
from app.modules.auth.service import AuthContext
from app.modules.knowledge.model import AnswerModel
from app.modules.knowledge.schemas import Citation, QuestionResponse
from app.modules.retrieval.schemas import SearchHit, SearchRequest
from app.modules.retrieval.service import search_documents, search_hits_are_current

EVIDENCE_LIMIT = 4
EXCERPT_LIMIT = 800
EXCERPTS_PER_HIT = 8
INPUT_BYTE_LIMIT = 6000
SOURCE_SENTENCE = re.compile(r"\S.*?(?:[.!?](?=\s|$)|$)", re.MULTILINE)
logger = get_logger(__name__)


def _insufficient_evidence() -> QuestionResponse:
    return QuestionResponse(
        status="insufficient_evidence",
        answer="I don't have enough accessible document evidence to answer this question.",
        citations=[],
    )


def _model_evidence(
    question: str, hits: list[SearchHit]
) -> tuple[str, list[Citation], list[SearchHit]]:
    excerpts: list[dict[str, int | str]] = []
    sources: list[SearchHit] = []
    citations: list[Citation] = []
    seen: set[tuple[uuid.UUID, int, int, int]] = set()
    input_json = ""
    for hit in hits:
        # Keep complete sentences or lines rather than letting the model splice source text.
        segments = SOURCE_SENTENCE.finditer(hit.passage[: EXCERPT_LIMIT + 1])
        for segment in islice(segments, EXCERPTS_PER_HIT):
            if segment.end() > EXCERPT_LIMIT:
                break
            quote = segment.group().rstrip()
            start = hit.source_start + segment.start()
            end = start + len(quote)
            key = (hit.document_id, hit.source_position, start, end)
            if key in seen:
                continue
            excerpt: dict[str, int | str] = {"id": len(excerpts) + 1, "text": quote}
            candidate = json.dumps(
                {"question": question, "excerpts": [*excerpts, excerpt]}, ensure_ascii=False
            )
            if len(candidate.encode()) > INPUT_BYTE_LIMIT:
                break
            citations.append(
                Citation(
                    document_id=hit.document_id,
                    filename=hit.filename,
                    chunk_position=hit.chunk_position,
                    source_position=hit.source_position,
                    page_number=hit.page_number,
                    source_start=start,
                    source_end=end,
                    quote=quote,
                )
            )
            seen.add(key)
            excerpts.append(excerpt)
            input_json = candidate
            if not sources or sources[-1] != hit:
                sources.append(hit)
    return input_json, citations, sources


async def answer_question(
    db: AsyncSession, *, actor: AuthContext, org_id: uuid.UUID, question: str, model: AnswerModel
) -> QuestionResponse:
    started = perf_counter()
    try:
        hits = await search_documents(
            db,
            actor=actor,
            org_id=org_id,
            request=SearchRequest(query=question, mode="hybrid", limit=EVIDENCE_LIMIT),
        )
    finally:
        logger.info("question_retrieval", duration_ms=round((perf_counter() - started) * 1000, 2))
    if not hits:
        return _insufficient_evidence()

    input_json, candidates, evidence = _model_evidence(question, hits)
    if not evidence:
        return _insufficient_evidence()

    # Permissions and indexed content may change while the model is running.
    await db.rollback()
    started = perf_counter()
    try:
        selections = await model.select_evidence(input_json)
    finally:
        logger.info("question_generation", duration_ms=round((perf_counter() - started) * 1000, 2))
    if not selections or any(not 1 <= selected <= len(candidates) for selected in selections):
        return _insufficient_evidence()
    if not await search_hits_are_current(db, actor=actor, org_id=org_id, hits=evidence):
        return _insufficient_evidence()

    citations = [candidates[selected - 1] for selected in dict.fromkeys(selections)]
    return QuestionResponse(
        status="answered",
        answer="\n\n".join(citation.quote for citation in citations),
        citations=citations,
    )
