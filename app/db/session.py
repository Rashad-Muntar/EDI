from __future__ import annotations

from collections.abc import AsyncGenerator

from sqlalchemy import text
from sqlalchemy.engine import URL, make_url
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.core.config import get_settings

_engine: AsyncEngine | None = None
_session_factory: async_sessionmaker[AsyncSession] | None = None


def database_connection_options(value: str) -> tuple[URL, dict[str, str]]:
    url = make_url(value)
    if url.drivername != "postgresql":
        return url, {}
    if (
        url.host
        and url.host.lower().endswith((".supabase.co", ".pooler.supabase.com"))
        and "sslmode" not in url.query
    ):
        url = url.update_query_dict({"sslmode": "require"})
    # asyncpg parses libpq-style TLS options when they arrive in its DSN.
    return url.set(drivername="postgresql+asyncpg", query={}), {
        "dsn": url.render_as_string(hide_password=False),
    }


def get_engine() -> AsyncEngine:
    global _engine
    if _engine is None:
        settings = get_settings()
        url, connect_args = database_connection_options(settings.database_url)
        _engine = create_async_engine(
            url,
            connect_args=connect_args,
            pool_pre_ping=True,
            hide_parameters=True,
            future=True,
        )
    return _engine


def get_session_factory() -> async_sessionmaker[AsyncSession]:
    global _session_factory
    if _session_factory is None:
        _session_factory = async_sessionmaker(
            bind=get_engine(),
            class_=AsyncSession,
            expire_on_commit=False,
            autoflush=False,
        )
    return _session_factory


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    session_factory = get_session_factory()
    async with session_factory() as session:
        try:
            yield session
        except Exception:
            await session.rollback()
            raise


async def check_database_connection() -> bool:
    engine = get_engine()
    async with engine.connect() as conn:
        await conn.execute(text("SELECT 1"))
    return True


async def dispose_engine() -> None:
    global _engine, _session_factory
    if _engine is not None:
        await _engine.dispose()
        _engine = None
        _session_factory = None
