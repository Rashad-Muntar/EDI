from __future__ import annotations

import logging
from collections.abc import AsyncGenerator, Iterator
from io import StringIO

import httpx
import pytest
import structlog
from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import Settings, get_settings
from app.core.logging import configure_logging
from app.core.security import hash_password
from app.db.models import Base, Organization, OrganizationMembership, User
from app.db.session import get_db
from app.main import create_app


@pytest.fixture
def json_logging(monkeypatch: pytest.MonkeyPatch) -> Iterator[StringIO]:
    previous = structlog.get_config()
    root = logging.getLogger()
    level = root.level
    monkeypatch.setattr(root, "handlers", root.handlers.copy())
    for name in (
        "uvicorn",
        "uvicorn.error",
        "uvicorn.access",
        "celery",
        "celery.task",
        "celery.redirected",
    ):
        runtime = logging.getLogger(name)
        monkeypatch.setattr(runtime, "handlers", runtime.handlers.copy())
        monkeypatch.setattr(runtime, "propagate", runtime.propagate)
        monkeypatch.setattr(runtime, "disabled", runtime.disabled)
    configure_logging("INFO")
    structlog.configure(cache_logger_on_first_use=False)
    stream = StringIO()
    handler = root.handlers[0]
    assert isinstance(handler, logging.StreamHandler)
    handler.setStream(stream)
    try:
        yield stream
    finally:
        root.setLevel(level)
        structlog.configure(**previous)


@pytest.fixture
def test_settings() -> Settings:
    return Settings(
        app_env="testing",
        jwt_secret_key="test-secret-key-at-least-32-chars-long-for-unit-tests",
        cookie_secure=False,
        access_token_ttl_minutes=15,
        refresh_token_ttl_days=7,
    )


@pytest.fixture
async def db_session() -> AsyncGenerator[AsyncSession, None]:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")

    @event.listens_for(engine.sync_engine, "connect")
    def _enable_fks(dbapi_conn, _record) -> None:
        cursor = dbapi_conn.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    session_factory = async_sessionmaker(
        bind=engine,
        class_=AsyncSession,
        expire_on_commit=False,
        autoflush=False,
    )
    async with session_factory() as session:
        yield session

    await engine.dispose()


@pytest.fixture
async def client(
    db_session: AsyncSession,
    test_settings: Settings,
) -> AsyncGenerator[httpx.AsyncClient, None]:
    app = create_app()

    async def _override_get_db() -> AsyncGenerator[AsyncSession, None]:
        yield db_session

    app.dependency_overrides[get_db] = _override_get_db
    app.dependency_overrides[get_settings] = lambda: test_settings

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as http_client:
        yield http_client


@pytest.fixture
async def seed_data(db_session: AsyncSession) -> dict[str, object]:
    """Create two isolated organizations, a super admin, org admins, employees, and a multi-org."""
    org_a = Organization(name="Acme Insurance", slug="acme-insurance", is_active=True)
    org_b = Organization(name="Beacon Mutual", slug="beacon-mutual", is_active=True)
    db_session.add_all([org_a, org_b])
    await db_session.flush()

    pw_hash = hash_password("StrongPass123!")

    super_admin = User(
        email="super@platform.example.com",
        full_name="Super Admin",
        password_hash=pw_hash,
        is_super_admin=True,
        is_active=True,
    )
    acme_admin = User(
        email="admin@acme.example.com",
        full_name="Acme Admin",
        password_hash=pw_hash,
        is_active=True,
    )
    acme_employee = User(
        email="emp@acme.example.com",
        full_name="Acme Employee",
        password_hash=pw_hash,
        is_active=True,
    )
    beacon_admin = User(
        email="admin@beacon.example.com",
        full_name="Beacon Admin",
        password_hash=pw_hash,
        is_active=True,
    )
    multi_user = User(
        email="multi@both.example.com",
        full_name="Multi Org User",
        password_hash=pw_hash,
        is_active=True,
    )
    inactive_user = User(
        email="inactive@acme.example.com",
        full_name="Inactive User",
        password_hash=pw_hash,
        is_active=False,
    )
    db_session.add_all(
        [super_admin, acme_admin, acme_employee, beacon_admin, multi_user, inactive_user]
    )
    await db_session.flush()

    db_session.add_all(
        [
            OrganizationMembership(
                organization_id=org_a.id, user_id=acme_admin.id, role="org_admin"
            ),
            OrganizationMembership(
                organization_id=org_a.id, user_id=acme_employee.id, role="employee"
            ),
            OrganizationMembership(
                organization_id=org_b.id, user_id=beacon_admin.id, role="org_admin"
            ),
            OrganizationMembership(
                organization_id=org_a.id, user_id=multi_user.id, role="employee"
            ),
            OrganizationMembership(
                organization_id=org_b.id, user_id=multi_user.id, role="org_admin"
            ),
            OrganizationMembership(
                organization_id=org_a.id, user_id=inactive_user.id, role="employee"
            ),
        ]
    )
    await db_session.commit()

    return {
        "password": "StrongPass123!",
        "org_a": org_a,
        "org_b": org_b,
        "super_admin": super_admin,
        "acme_admin": acme_admin,
        "acme_employee": acme_employee,
        "beacon_admin": beacon_admin,
        "multi_user": multi_user,
        "inactive_user": inactive_user,
    }
