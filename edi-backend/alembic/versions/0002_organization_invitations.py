"""Add invitations for organization memberships."""

import sqlalchemy as sa

from alembic import op

revision = "0002_organization_invitations"
down_revision = "0001_initial_auth_and_orgs"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "organization_invitations",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("email", sa.String(320), nullable=False),
        sa.Column("role", sa.String(32), nullable=False),
        sa.Column("token_hash", sa.String(64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("accepted_at", sa.DateTime(timezone=True)),
        sa.Column("revoked_at", sa.DateTime(timezone=True)),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("token_hash"),
        sa.CheckConstraint("role IN ('org_admin', 'employee')", name="valid_invitation_role"),
    )
    op.create_index(
        "ix_org_invitations_org_email", "organization_invitations", ["organization_id", "email"]
    )
    op.create_index(
        "ix_org_invitations_org_created",
        "organization_invitations",
        ["organization_id", "created_at"],
    )


def downgrade() -> None:
    op.drop_table("organization_invitations")
