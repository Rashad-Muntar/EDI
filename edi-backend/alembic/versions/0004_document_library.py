"""Allow deleted document records to retain only lifecycle metadata."""

import sqlalchemy as sa

from alembic import op

revision = "0004_document_library"
down_revision = "0003_document_uploads"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("documents") as batch:
        batch.add_column(sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True))
        batch.alter_column("original_filename", existing_type=sa.String(255), nullable=True)
        batch.alter_column("content_type", existing_type=sa.String(100), nullable=True)
        batch.alter_column("size_bytes", existing_type=sa.Integer(), nullable=True)
        batch.alter_column("storage_key", existing_type=sa.Uuid(), nullable=True)
        batch.create_check_constraint(
            "valid_document_status",
            "status IN ('uploaded', 'queued', 'processing', 'indexed', 'failed', 'deleted')",
        )


def downgrade() -> None:
    deleted = op.get_bind().execute(
        sa.text("SELECT 1 FROM documents WHERE status = 'deleted' LIMIT 1")
    ).first()
    if deleted is not None:
        raise RuntimeError("Cannot downgrade while deleted document records exist.")

    with op.batch_alter_table("documents") as batch:
        batch.drop_constraint(op.f("ck_documents_valid_document_status"), type_="check")
        batch.alter_column("original_filename", existing_type=sa.String(255), nullable=False)
        batch.alter_column("content_type", existing_type=sa.String(100), nullable=False)
        batch.alter_column("size_bytes", existing_type=sa.Integer(), nullable=False)
        batch.alter_column("storage_key", existing_type=sa.Uuid(), nullable=False)
        batch.drop_column("deleted_at")
