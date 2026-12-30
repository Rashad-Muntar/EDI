"""Persist digital extraction jobs and extracted pages."""

import sqlalchemy as sa

from alembic import op

revision = "0006_digital_ingestion"
down_revision = "0005_document_permissions"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "processing_jobs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("document_id", sa.Uuid(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("generation", sa.Integer(), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("dispatched_at", sa.DateTime(timezone=True)),
        sa.Column("failure_code", sa.String(48)),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(
            ["organization_id", "document_id"],
            ["documents.organization_id", "documents.id"],
            name="fk_processing_jobs_document",
            ondelete="CASCADE",
        ),
        sa.UniqueConstraint(
            "organization_id", "document_id", name="uq_processing_jobs_org_document"
        ),
        sa.CheckConstraint(
            "status IN ('queued', 'processing', 'succeeded', 'failed')",
            name="valid_processing_job_status",
        ),
    )
    op.create_index(
        "ix_processing_jobs_org_created", "processing_jobs", ["organization_id", "created_at"]
    )
    op.create_table(
        "extracted_pages",
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("document_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("page_number", sa.Integer()),
        sa.Column("text", sa.Text(), nullable=False),
        sa.PrimaryKeyConstraint("organization_id", "document_id", "position"),
        sa.ForeignKeyConstraint(
            ["organization_id", "document_id"],
            ["documents.organization_id", "documents.id"],
            name="fk_extracted_pages_document",
            ondelete="CASCADE",
        ),
    )


def downgrade() -> None:
    if op.get_bind().execute(sa.text("SELECT 1 FROM processing_jobs LIMIT 1")).first():
        raise RuntimeError("Cannot downgrade while processing jobs exist.")
    if op.get_bind().execute(sa.text("SELECT 1 FROM extracted_pages LIMIT 1")).first():
        raise RuntimeError("Cannot downgrade while extracted pages exist.")
    op.drop_table("extracted_pages")
    op.drop_table("processing_jobs")
