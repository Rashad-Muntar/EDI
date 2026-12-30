from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import (
    JSON,
    CheckConstraint,
    ForeignKeyConstraint,
    Index,
    String,
    UniqueConstraint,
    Uuid,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

ACTIVE_RUNS = text("status IN ('queued', 'running')")


class EvaluationRun(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "evaluation_runs"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "requested_by"],
            ["organization_memberships.organization_id", "organization_memberships.user_id"],
            name="fk_evaluation_runs_requester",
            ondelete="CASCADE",
        ),
        UniqueConstraint("organization_id", "id", name="uq_evaluation_runs_org_id"),
        CheckConstraint(
            "status IN ('queued', 'running', 'completed', 'failed')", name="valid_status"
        ),
        Index("ix_evaluation_runs_created", "organization_id", "created_at", "id"),
        Index(
            "uq_evaluation_runs_active_org",
            "organization_id",
            unique=True,
            postgresql_where=ACTIVE_RUNS,
            sqlite_where=ACTIVE_RUNS,
        ),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    requested_by: Mapped[uuid.UUID] = mapped_column(Uuid)
    requester_session_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    dataset_version: Mapped[str] = mapped_column(String(64))
    config_version: Mapped[str] = mapped_column(String(64))
    configuration: Mapped[dict[str, Any]] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String(16))
    failure_code: Mapped[str | None] = mapped_column(String(64))


class EvaluationResult(Base):
    __tablename__ = "evaluation_results"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "run_id"],
            ["evaluation_runs.organization_id", "evaluation_runs.id"],
            name="fk_evaluation_results_run",
            ondelete="CASCADE",
        ),
        CheckConstraint("status IN ('completed', 'failed', 'pending')", name="valid_status"),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    run_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    strategy: Mapped[str] = mapped_column(String(32), primary_key=True)
    question_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    status: Mapped[str] = mapped_column(String(16))
    result: Mapped[dict[str, Any] | None] = mapped_column(JSON(none_as_null=True))
