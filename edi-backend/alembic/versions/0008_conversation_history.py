"""Persist private conversation turns and historical evidence references."""

import sqlalchemy as sa

from alembic import op

revision = "0008_conversation_history"
down_revision = "0007_document_index"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "conversations",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("owner_id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "owner_id"],
            ["organization_memberships.organization_id", "organization_memberships.user_id"],
            name="fk_conversations_owner",
            ondelete="CASCADE",
        ),
        sa.UniqueConstraint("organization_id", "id", name="uq_conversations_org_id"),
    )
    op.create_index(
        "ix_conversations_owner_created",
        "conversations",
        ["organization_id", "owner_id", "created_at", "id"],
    )
    op.create_table(
        "conversation_turns",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("conversation_id", sa.Uuid(), nullable=False),
        sa.Column("question", sa.Text(), nullable=False),
        sa.Column("answer_status", sa.String(24), nullable=False),
        sa.Column("evidence_count", sa.Integer(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "conversation_id"],
            ["conversations.organization_id", "conversations.id"],
            name="fk_conversation_turns_conversation",
            ondelete="CASCADE",
        ),
        sa.UniqueConstraint("organization_id", "id", name="uq_conversation_turns_org_id"),
        sa.CheckConstraint(
            "(answer_status = 'answered' AND evidence_count > 0) OR "
            "(answer_status = 'insufficient_evidence' AND evidence_count = 0)",
            name="valid_answer_evidence_count",
        ),
    )
    op.create_index(
        "ix_conversation_turns_created",
        "conversation_turns",
        ["organization_id", "conversation_id", "created_at", "id"],
    )
    op.create_table(
        "message_evidence",
        sa.Column("organization_id", sa.Uuid(), primary_key=True),
        sa.Column("turn_id", sa.Uuid(), primary_key=True),
        sa.Column("position", sa.Integer(), primary_key=True),
        sa.Column("document_id", sa.Uuid(), nullable=False),
        sa.Column("chunk_position", sa.Integer(), nullable=False),
        sa.Column("source_fingerprint", sa.String(64), nullable=False),
        sa.Column("quote_start", sa.Integer()),
        sa.Column("quote_end", sa.Integer()),
        sa.ForeignKeyConstraint(
            ["organization_id", "turn_id"],
            ["conversation_turns.organization_id", "conversation_turns.id"],
            name="fk_message_evidence_turn",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "document_id"],
            ["documents.organization_id", "documents.id"],
            name="fk_message_evidence_document",
            ondelete="CASCADE",
        ),
        sa.CheckConstraint(
            "(quote_start IS NULL AND quote_end IS NULL) OR "
            "(quote_start IS NOT NULL AND quote_end IS NOT NULL "
            "AND quote_start >= 0 AND quote_end > quote_start)",
            name="valid_evidence_quote_offsets",
        ),
    )
    op.create_index(
        "ix_message_evidence_document", "message_evidence", ["organization_id", "document_id"]
    )


def downgrade() -> None:
    if op.get_bind().execute(sa.text("SELECT 1 FROM conversations LIMIT 1")).first():
        raise RuntimeError("Cannot downgrade while conversation history exists.")
    op.drop_table("message_evidence")
    op.drop_table("conversation_turns")
    op.drop_table("conversations")
