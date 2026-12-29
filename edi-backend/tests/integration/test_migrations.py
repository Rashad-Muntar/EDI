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

    run_alembic("upgrade", "head")
    sync_engine = create_engine(f"sqlite:///{db_file.as_posix()}")
    try:
        tables_after_up = set(inspect(sync_engine).get_table_names())
        assert {
            "organizations",
            "users",
            "organization_memberships",
            "organization_invitations",
            "documents",
            "auth_sessions",
            "audit_events",
            "alembic_version",
        }.issubset(tables_after_up)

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
