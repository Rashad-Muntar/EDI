from __future__ import annotations

import pytest
from sqlalchemy import event, inspect
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.db.models import AuditEvent, Base, Organization, OrganizationMembership, User


async def _make_sqlite_engine():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")

    @event.listens_for(engine.sync_engine, "connect")
    def _enable_fks(dbapi_conn, _record):
        cursor = dbapi_conn.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    return engine


@pytest.mark.asyncio
async def test_schema_creates_all_tables() -> None:
    engine = await _make_sqlite_engine()
    try:
        async with engine.connect() as conn:
            tables = await conn.run_sync(lambda c: set(inspect(c).get_table_names()))
        assert tables == {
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
        }
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_membership_role_check_and_uniqueness_enforced() -> None:
    engine = await _make_sqlite_engine()
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with session_factory() as session:
            org = Organization(name="Acme Insurance", slug="acme-insurance")
            user = User(
                email="alice@acme.test",
                full_name="Alice",
                password_hash="hashed",
            )
            session.add_all([org, user])
            await session.commit()
            org_id, user_id = org.id, user.id

            # Invalid role violates CHECK constraint
            bad = OrganizationMembership(
                organization_id=org_id,
                user_id=user_id,
                role="super_hacker",
            )
            session.add(bad)
            with pytest.raises(IntegrityError):
                await session.commit()
            await session.rollback()

            # Valid membership succeeds
            m1 = OrganizationMembership(
                organization_id=org_id,
                user_id=user_id,
                role="org_admin",
            )
            session.add(m1)
            await session.commit()

            # Duplicate (org, user) violates UNIQUE constraint
            m2 = OrganizationMembership(
                organization_id=org_id,
                user_id=user_id,
                role="employee",
            )
            session.add(m2)
            with pytest.raises(IntegrityError):
                await session.commit()
            await session.rollback()

            # Audit event stores JSON payload
            ev = AuditEvent(
                organization_id=org_id,
                actor_user_id=user_id,
                event_type="org.created",
                event_metadata={"slug": "acme-insurance"},
            )
            session.add(ev)
            await session.commit()
            assert ev.id is not None
    finally:
        await engine.dispose()
