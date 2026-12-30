"""Constrain individual document read grants to the owning organization."""

import sqlalchemy as sa

from alembic import op

revision = "0005_document_permissions"
down_revision = "0004_document_library"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("documents") as batch:
        batch.create_unique_constraint("uq_documents_org_id", ["organization_id", "id"])

    op.create_table(
        "document_permissions",
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("document_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.PrimaryKeyConstraint("organization_id", "document_id", "user_id"),
        sa.ForeignKeyConstraint(
            ["organization_id", "document_id"],
            ["documents.organization_id", "documents.id"],
            name="fk_document_permissions_document",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "user_id"],
            ["organization_memberships.organization_id", "organization_memberships.user_id"],
            name="fk_document_permissions_membership",
            ondelete="CASCADE",
        ),
    )
    op.create_index(
        "ix_document_permissions_org_user", "document_permissions", ["organization_id", "user_id"]
    )


def downgrade() -> None:
    grants = op.get_bind().execute(
        sa.text("SELECT 1 FROM document_permissions LIMIT 1")
    ).first()
    if grants is not None:
        raise RuntimeError("Cannot downgrade while document grants exist.")

    op.drop_table("document_permissions")
    with op.batch_alter_table("documents") as batch:
        batch.drop_constraint("uq_documents_org_id", type_="unique")
