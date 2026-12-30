"""Allow platform evaluation requesters without an organization membership."""

import sqlalchemy as sa

from alembic import op

revision = "0011_evaluation_platform_admin"
down_revision = "0010_invitation_rejection"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # A running benchmark writes to users and evaluation_runs in separate transactions.
    # Take the referenced table locks first so a busy benchmark can keep reporting progress.
    if op.get_context().dialect.name == "postgresql":
        op.execute("LOCK TABLE users, organizations IN SHARE ROW EXCLUSIVE MODE NOWAIT")
    with op.batch_alter_table("evaluation_runs") as batch:
        batch.drop_constraint("fk_evaluation_runs_requester", type_="foreignkey")
        batch.create_foreign_key(
            "fk_evaluation_runs_organization", "organizations", ["organization_id"], ["id"],
            ondelete="CASCADE",
        )
        batch.create_foreign_key(
            "fk_evaluation_runs_user", "users", ["requested_by"], ["id"], ondelete="CASCADE"
        )


def downgrade() -> None:
    if op.get_bind().execute(sa.text(
        "SELECT 1 FROM evaluation_runs r WHERE NOT EXISTS ("
        "SELECT 1 FROM organization_memberships m "
        "WHERE m.organization_id = r.organization_id AND m.user_id = r.requested_by) LIMIT 1"
    )).first():
        raise RuntimeError("Cannot downgrade while a run has a requester without membership.")
    with op.batch_alter_table("evaluation_runs") as batch:
        batch.drop_constraint("fk_evaluation_runs_organization", type_="foreignkey")
        batch.drop_constraint("fk_evaluation_runs_user", type_="foreignkey")
        batch.create_foreign_key(
            "fk_evaluation_runs_requester", "organization_memberships",
            ["organization_id", "requested_by"], ["organization_id", "user_id"],
            ondelete="CASCADE",
        )
