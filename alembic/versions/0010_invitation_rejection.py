"""Record an invitation rejected by its recipient."""

import sqlalchemy as sa

from alembic import op

revision = "0010_invitation_rejection"
down_revision = "0009_evaluation"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "organization_invitations",
        sa.Column("rejected_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("organization_invitations", "rejected_at")
