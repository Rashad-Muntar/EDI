from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from sqlalchemy import create_engine, inspect


def test_alembic_upgrade_downgrade_upgrade_cycle(tmp_path: Path) -> None:
    db_file = tmp_path / "migration_test.db"
    backend_dir = Path(__file__).resolve().parents[2]
    env = os.environ.copy()
    env["DATABASE_URL"] = f"sqlite+aiosqlite:///{db_file.as_posix()}"

    def run_alembic(*args: str) -> None:
        result = subprocess.run(
            [sys.executable, "-m", "alembic", *args],
            cwd=backend_dir,
            env=env,
            capture_output=True,
            text=True,
        )
        assert result.returncode == 0, f"alembic {' '.join(args)} failed:\n{result.stderr}"

    run_alembic("upgrade", "0003_document_uploads")
    sync_engine = create_engine(f"sqlite:///{db_file.as_posix()}")
    try:
        with sync_engine.begin() as connection:
            org_id, user_id, document_id, key = [str(value) * 32 for value in range(1, 5)]
            connection.exec_driver_sql(
                "INSERT INTO organizations (id, name, slug) VALUES (?, ?, ?)",
                (org_id, "Example", "example"),
            )
            connection.exec_driver_sql(
                "INSERT INTO users (id, email, full_name, password_hash) VALUES (?, ?, ?, ?)",
                (user_id, "member@example.org", "Example Member", "test-fixture"),
            )
            connection.exec_driver_sql(
                "INSERT INTO documents "
                "(id, organization_id, uploader_id, original_filename, content_type, size_bytes, "
                "storage_key, access_policy, status) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    document_id,
                    org_id,
                    user_id,
                    "existing.pdf",
                    "application/pdf",
                    100,
                    key,
                    "private",
                    "uploaded",
                ),
            )

        run_alembic("upgrade", "head")
        tables_after_up = set(inspect(sync_engine).get_table_names())
        assert {
            "organizations",
            "users",
            "organization_memberships",
            "organization_invitations",
            "documents",
            "document_permissions",
            "processing_jobs",
            "extracted_pages",
            "document_chunks",
            "conversations",
            "conversation_turns",
            "message_evidence",
            "evaluation_runs",
            "evaluation_results",
            "auth_sessions",
            "audit_events",
            "alembic_version",
        }.issubset(tables_after_up)

        columns = {
            column["name"]: column for column in inspect(sync_engine).get_columns("documents")
        }
        assert "deleted_at" in columns
        assert columns["storage_key"]["nullable"]
        with sync_engine.connect() as connection:
            existing = connection.exec_driver_sql(
                "SELECT original_filename, storage_key, status, deleted_at FROM documents"
            ).one()
        assert existing == ("existing.pdf", key, "uploaded", None)

        foreign_keys = inspect(sync_engine).get_foreign_keys("document_permissions")
        assert {tuple(key["constrained_columns"]) for key in foreign_keys} == {
            ("organization_id", "document_id"),
            ("organization_id", "user_id"),
        }
        assert inspect(sync_engine).get_foreign_keys("document_chunks")[0]["referred_table"] == (
            "extracted_pages"
        )
        assert {
            tuple(key["constrained_columns"])
            for key in inspect(sync_engine).get_foreign_keys("message_evidence")
        } == {("organization_id", "turn_id"), ("organization_id", "document_id")}
        run_alembic("downgrade", "0008_conversation_history")
        assert "evaluation_runs" not in inspect(sync_engine).get_table_names()
        run_alembic("downgrade", "0007_document_index")
        assert "conversations" not in inspect(sync_engine).get_table_names()
        run_alembic("downgrade", "0006_digital_ingestion")
        assert "document_chunks" not in inspect(sync_engine).get_table_names()
        run_alembic("downgrade", "0005_document_permissions")
        assert "processing_jobs" not in inspect(sync_engine).get_table_names()
        assert "extracted_pages" not in inspect(sync_engine).get_table_names()

        run_alembic("downgrade", "0004_document_library")
        assert "document_permissions" not in inspect(sync_engine).get_table_names()

        run_alembic("downgrade", "0003_document_uploads")
        columns = {
            column["name"]: column for column in inspect(sync_engine).get_columns("documents")
        }
        assert "deleted_at" not in columns
        assert not columns["storage_key"]["nullable"]

        run_alembic("downgrade", "0002_organization_invitations")
        assert "documents" not in inspect(sync_engine).get_table_names()
        assert "organization_invitations" in inspect(sync_engine).get_table_names()

        run_alembic("downgrade", "0001_initial_auth_and_orgs")
        assert "organization_invitations" not in inspect(sync_engine).get_table_names()
        assert "organization_memberships" in inspect(sync_engine).get_table_names()

        run_alembic("downgrade", "base")
        tables_after_down = set(inspect(sync_engine).get_table_names())
        assert "organizations" not in tables_after_down
        assert "users" not in tables_after_down

        run_alembic("upgrade", "head")
        tables_after_reup = set(inspect(sync_engine).get_table_names())
        assert "organizations" in tables_after_reup
        assert "audit_events" in tables_after_reup
    finally:
        sync_engine.dispose()
