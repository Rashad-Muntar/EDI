from __future__ import annotations

import uuid
from collections import defaultdict
from hashlib import sha256

from sqlalchemy import ColumnElement, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import DependencyUnavailableError, NotFoundError
from app.modules.auth.service import AuthContext, active_membership, ensure_utc
from app.modules.knowledge.model import AnswerModel
from app.modules.knowledge.models import Conversation, ConversationTurn, MessageEvidence
from app.modules.knowledge.schemas import (
    Citation,
    ConversationHistory,
    ConversationList,
    ConversationSummary,
    QuestionResponse,
    SavedTurn,
)
from app.modules.knowledge.service import answer_question, cited_answer, insufficient_evidence
from app.modules.retrieval.schemas import SearchHit
from app.modules.retrieval.service import SourceKey, load_readable_search_hits


def _membership_scope(actor: AuthContext, org_id: uuid.UUID) -> ColumnElement[bool]:
    if actor.membership_for(org_id) is None:
        raise NotFoundError("Organization not found.", code="ORG_NOT_FOUND")
    return active_membership(actor.user_id, org_id)


async def _owned_conversation(
    db: AsyncSession, actor: AuthContext, org_id: uuid.UUID, conversation_id: uuid.UUID
) -> Conversation:
    conversation = await db.scalar(
        select(Conversation).where(
            Conversation.id == conversation_id,
            Conversation.organization_id == org_id,
            Conversation.owner_id == actor.user_id,
            _membership_scope(actor, org_id),
        )
    )
    if conversation is None:
        raise NotFoundError("Conversation not found.", code="CONVERSATION_NOT_FOUND")
    return conversation


async def create_conversation(
    db: AsyncSession, *, actor: AuthContext, org_id: uuid.UUID
) -> ConversationSummary:
    if not await db.scalar(select(_membership_scope(actor, org_id))):
        raise NotFoundError("Organization not found.", code="ORG_NOT_FOUND")
    conversation = Conversation(organization_id=org_id, owner_id=actor.user_id)
    db.add(conversation)
    try:
        await db.commit()
    except SQLAlchemyError:
        raise DependencyUnavailableError(
            "Conversation storage is unavailable.", code="CONVERSATION_STORAGE_UNAVAILABLE"
        ) from None
    return ConversationSummary.model_validate(conversation)


async def list_conversations(
    db: AsyncSession, *, actor: AuthContext, org_id: uuid.UUID, limit: int, offset: int
) -> ConversationList:
    conversations = await db.scalars(
        select(Conversation)
        .where(
            Conversation.organization_id == org_id,
            Conversation.owner_id == actor.user_id,
            _membership_scope(actor, org_id),
        )
        .order_by(Conversation.created_at.desc(), Conversation.id.desc())
        .limit(limit)
        .offset(offset)
    )
    return ConversationList(
        items=[ConversationSummary.model_validate(row) for row in conversations],
        limit=limit,
        offset=offset,
    )


def _source_fingerprint(hit: SearchHit) -> str:
    snapshot = f"{ensure_utc(hit.document_updated_at).isoformat()}\n{hit.model_dump_json()}"
    return sha256(snapshot.encode()).hexdigest()


async def save_question(
    db: AsyncSession,
    *,
    actor: AuthContext,
    org_id: uuid.UUID,
    conversation_id: uuid.UUID,
    question: str,
    model: AnswerModel,
) -> SavedTurn:
    await _owned_conversation(db, actor, org_id, conversation_id)
    generated = await answer_question(
        db, actor=actor, org_id=org_id, question=question, model=model
    )
    # Generation releases its transaction. Recheck ownership and membership before writing.
    await _owned_conversation(db, actor, org_id, conversation_id)

    response = generated.response
    cited_keys = {
        (citation.document_id, citation.chunk_position) for citation in response.citations
    }
    fingerprints = {
        (hit.document_id, hit.chunk_position): _source_fingerprint(hit) for hit in generated.sources
    }
    links: list[tuple[uuid.UUID, int, int | None, int | None]] = [
        (citation.document_id, citation.chunk_position, citation.source_start, citation.source_end)
        for citation in response.citations
    ]
    links.extend(
        (doc_id, position, None, None)
        for doc_id, position in fingerprints
        if (doc_id, position) not in cited_keys
    )
    turn = ConversationTurn(
        organization_id=org_id,
        conversation_id=conversation_id,
        question=question,
        answer_status=response.status,
        evidence_count=len(links),
    )
    db.add(turn)
    try:
        await db.flush()
        db.add_all(
            MessageEvidence(
                organization_id=org_id,
                turn_id=turn.id,
                position=index,
                document_id=document_id,
                chunk_position=chunk_position,
                source_fingerprint=fingerprints[document_id, chunk_position],
                quote_start=start,
                quote_end=end,
            )
            for index, (document_id, chunk_position, start, end) in enumerate(links, start=1)
        )
        await db.commit()
    except SQLAlchemyError:
        raise DependencyUnavailableError(
            "Conversation storage is unavailable.", code="CONVERSATION_STORAGE_UNAVAILABLE"
        ) from None
    return SavedTurn(
        id=turn.id, question=turn.question, created_at=turn.created_at, response=response
    )


def _restore_response(
    turn: ConversationTurn,
    links: list[MessageEvidence],
    sources: dict[SourceKey, SearchHit],
    fingerprints: dict[SourceKey, str],
) -> QuestionResponse | None:
    if turn.answer_status == "insufficient_evidence":
        return insufficient_evidence()
    if len(links) != turn.evidence_count:
        return None
    citations = []
    for link in links:
        key = (link.document_id, link.chunk_position)
        if fingerprints.get(key) != link.source_fingerprint:
            return None
        if link.quote_start is None or link.quote_end is None:
            continue
        source = sources[key]
        start = link.quote_start - source.source_start
        end = link.quote_end - source.source_start
        if not 0 <= start < end <= len(source.passage):
            return None
        citations.append(
            Citation(
                document_id=source.document_id,
                filename=source.filename,
                chunk_position=source.chunk_position,
                source_position=source.source_position,
                page_number=source.page_number,
                source_start=link.quote_start,
                source_end=link.quote_end,
                quote=source.passage[start:end],
            )
        )
    return cited_answer(citations) if citations else None


async def conversation_history(
    db: AsyncSession,
    *,
    actor: AuthContext,
    org_id: uuid.UUID,
    conversation_id: uuid.UUID,
    limit: int,
    offset: int,
) -> ConversationHistory:
    conversation = await _owned_conversation(db, actor, org_id, conversation_id)
    turns = (
        await db.scalars(
            select(ConversationTurn)
            .where(
                ConversationTurn.organization_id == org_id,
                ConversationTurn.conversation_id == conversation_id,
                _membership_scope(actor, org_id),
            )
            .order_by(ConversationTurn.created_at.desc(), ConversationTurn.id.desc())
            .limit(limit)
            .offset(offset)
        )
    ).all()
    links_by_turn: dict[uuid.UUID, list[MessageEvidence]] = defaultdict(list)
    sources: dict[SourceKey, SearchHit] = {}
    if turns:
        links = (
            await db.scalars(
                select(MessageEvidence)
                .where(
                    MessageEvidence.organization_id == org_id,
                    MessageEvidence.turn_id.in_([turn.id for turn in turns]),
                )
                .order_by(MessageEvidence.turn_id, MessageEvidence.position)
            )
        ).all()
        for link in links:
            links_by_turn[link.turn_id].append(link)
        keys = list(dict.fromkeys((link.document_id, link.chunk_position) for link in links))
        sources = await load_readable_search_hits(db, actor=actor, org_id=org_id, keys=keys)
    fingerprints = {key: _source_fingerprint(hit) for key, hit in sources.items()}
    return ConversationHistory(
        id=conversation.id,
        created_at=conversation.created_at,
        limit=limit,
        offset=offset,
        items=[
            SavedTurn(
                id=turn.id,
                question=turn.question,
                created_at=turn.created_at,
                response=_restore_response(turn, links_by_turn[turn.id], sources, fingerprints),
            )
            for turn in turns
        ],
    )
