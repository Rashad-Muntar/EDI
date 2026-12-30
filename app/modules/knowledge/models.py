from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, UUIDPrimaryKeyMixin, utcnow


class Conversation(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "conversations"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "owner_id"],
            ["organization_memberships.organization_id", "organization_memberships.user_id"],
            name="fk_conversations_owner",
            ondelete="CASCADE",
        ),
        UniqueConstraint("organization_id", "id", name="uq_conversations_org_id"),
        Index("ix_conversations_owner_created", "organization_id", "owner_id", "created_at", "id"),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    owner_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, server_default=func.now()
    )


class ConversationTurn(UUIDPrimaryKeyMixin, Base):
    """A question and its stored response, with answered text normalized into evidence ranges."""

    __tablename__ = "conversation_turns"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "conversation_id"],
            ["conversations.organization_id", "conversations.id"],
            name="fk_conversation_turns_conversation",
            ondelete="CASCADE",
        ),
        UniqueConstraint("organization_id", "id", name="uq_conversation_turns_org_id"),
        CheckConstraint(
            "(answer_status = 'answered' AND evidence_count > 0) OR "
            "(answer_status = 'insufficient_evidence' AND evidence_count = 0)",
            name="valid_answer_evidence_count",
        ),
        Index(
            "ix_conversation_turns_created",
            "organization_id",
            "conversation_id",
            "created_at",
            "id",
        ),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    conversation_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    question: Mapped[str] = mapped_column(Text)
    answer_status: Mapped[str] = mapped_column(String(24))
    evidence_count: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, server_default=func.now()
    )


class MessageEvidence(Base):
    __tablename__ = "message_evidence"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "turn_id"],
            ["conversation_turns.organization_id", "conversation_turns.id"],
            name="fk_message_evidence_turn",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["organization_id", "document_id"],
            ["documents.organization_id", "documents.id"],
            name="fk_message_evidence_document",
            ondelete="CASCADE",
        ),
        CheckConstraint(
            "(quote_start IS NULL AND quote_end IS NULL) OR "
            "(quote_start IS NOT NULL AND quote_end IS NOT NULL "
            "AND quote_start >= 0 AND quote_end > quote_start)",
            name="valid_evidence_quote_offsets",
        ),
        Index("ix_message_evidence_document", "organization_id", "document_id"),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    turn_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    position: Mapped[int] = mapped_column(Integer, primary_key=True)
    document_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    chunk_position: Mapped[int] = mapped_column(Integer)
    source_fingerprint: Mapped[str] = mapped_column(String(64))
    quote_start: Mapped[int | None] = mapped_column(Integer)
    quote_end: Mapped[int | None] = mapped_column(Integer)
