"""Store source-linked chunks and index the approved embedding space."""

import sqlalchemy as sa
from pgvector.sqlalchemy import Vector

from alembic import op

revision = "0007_document_index"
down_revision = "0006_digital_ingestion"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "document_chunks",
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("document_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("source_position", sa.Integer(), nullable=False),
        sa.Column("source_start", sa.Integer(), nullable=False),
        sa.Column("source_end", sa.Integer(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("embedding", Vector(384).with_variant(sa.JSON(), "sqlite"), nullable=False),
        sa.Column("embedding_model", sa.String(128), nullable=False),
        sa.Column("embedding_revision", sa.String(40), nullable=False),
        sa.Column("embedding_dimensions", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("organization_id", "document_id", "position"),
        sa.ForeignKeyConstraint(
            ["organization_id", "document_id", "source_position"],
            [
                "extracted_pages.organization_id",
                "extracted_pages.document_id",
                "extracted_pages.position",
            ],
            name="fk_document_chunks_source",
            ondelete="CASCADE",
        ),
        sa.CheckConstraint(
            "source_start >= 0 AND source_end > source_start", name="valid_chunk_source_offsets"
        ),
        sa.CheckConstraint(
            "embedding_dimensions = 384 "
            "AND embedding_model = 'sentence-transformers/all-MiniLM-L6-v2' "
            "AND embedding_revision = '1110a243fdf4706b3f48f1d95db1a4f5529b4d41'",
            name="valid_chunk_embedding_profile",
        ),
    )
    op.create_index(
        "ix_document_chunks_source",
        "document_chunks",
        ["organization_id", "document_id", "source_position"],
    )
    if op.get_bind().dialect.name == "postgresql":
        op.create_index(
            "ix_document_chunks_embedding",
            "document_chunks",
            ["embedding"],
            postgresql_using="hnsw",
            postgresql_ops={"embedding": "vector_cosine_ops"},
        )
        op.create_index(
            "ix_document_chunks_fts",
            "document_chunks",
            [sa.text("to_tsvector('english'::regconfig, text)")],
            postgresql_using="gin",
        )


def downgrade() -> None:
    if op.get_bind().execute(sa.text("SELECT 1 FROM document_chunks LIMIT 1")).first():
        raise RuntimeError("Cannot downgrade while indexed chunks exist.")
    op.drop_table("document_chunks")
