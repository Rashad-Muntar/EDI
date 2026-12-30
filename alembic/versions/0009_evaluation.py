"""Persist evaluation comparisons and per-question results."""

import sqlalchemy as sa

from alembic import op

revision = "0009_evaluation"
down_revision = "0008_conversation_history"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "evaluation_runs",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("requested_by", sa.Uuid(), nullable=False),
        sa.Column("requester_session_id", sa.Uuid(), nullable=False),
        sa.Column("dataset_version", sa.String(64), nullable=False),
        sa.Column("config_version", sa.String(64), nullable=False),
        sa.Column("configuration", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("failure_code", sa.String(64)),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "requested_by"],
            ["organization_memberships.organization_id", "organization_memberships.user_id"],
            name="fk_evaluation_runs_requester",
            ondelete="CASCADE",
        ),
        sa.UniqueConstraint("organization_id", "id", name="uq_evaluation_runs_org_id"),
        sa.CheckConstraint(
            "status IN ('queued', 'running', 'completed', 'failed')", name="valid_status"
        ),
    )
    op.create_index(
        "ix_evaluation_runs_created", "evaluation_runs", ["organization_id", "created_at", "id"]
    )
    active = sa.text("status IN ('queued', 'running')")
    op.create_index(
        "uq_evaluation_runs_active_org",
        "evaluation_runs",
        ["organization_id"],
        unique=True,
        postgresql_where=active,
        sqlite_where=active,
    )
    op.create_table(
        "evaluation_results",
        sa.Column("organization_id", sa.Uuid(), primary_key=True),
        sa.Column("run_id", sa.Uuid(), primary_key=True),
        sa.Column("strategy", sa.String(32), primary_key=True),
        sa.Column("question_id", sa.String(64), primary_key=True),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("result", sa.JSON(none_as_null=True)),
        sa.ForeignKeyConstraint(
            ["organization_id", "run_id"],
            ["evaluation_runs.organization_id", "evaluation_runs.id"],
            name="fk_evaluation_results_run",
            ondelete="CASCADE",
        ),
        sa.CheckConstraint("status IN ('completed', 'failed', 'pending')", name="valid_status"),
    )


def downgrade() -> None:
    if op.get_bind().execute(sa.text("SELECT 1 FROM evaluation_runs LIMIT 1")).first():
        raise RuntimeError("Cannot downgrade while evaluation runs exist.")
    op.drop_table("evaluation_results")
    op.drop_table("evaluation_runs")
