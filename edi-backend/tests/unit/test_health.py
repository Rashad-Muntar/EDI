from __future__ import annotations

from unittest.mock import AsyncMock, patch

import httpx
import pytest

from app.main import create_app


@pytest.mark.asyncio
async def test_health_live_returns_ok() -> None:
    app = create_app()
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.get("/api/v1/health/live")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}
    assert "X-Correlation-ID" in resp.headers


@pytest.mark.asyncio
async def test_health_ready_ok_when_dependencies_up() -> None:
    app = create_app()
    transport = httpx.ASGITransport(app=app)
    with (
        patch("app.modules.health.router.check_database_connection", AsyncMock(return_value=True)),
        patch("app.modules.health.router._check_valkey", AsyncMock(return_value=True)),
    ):
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            resp = await client.get("/api/v1/health/ready")
    assert resp.status_code == 200
    assert resp.json() == {
        "status": "ready",
        "checks": {"database": "ok", "valkey": "ok"},
    }


@pytest.mark.asyncio
async def test_health_ready_503_when_dependency_down() -> None:
    app = create_app()
    transport = httpx.ASGITransport(app=app)
    with (
        patch(
            "app.modules.health.router.check_database_connection",
            AsyncMock(side_effect=ConnectionError("db password leaked")),
        ),
        patch("app.modules.health.router._check_valkey", AsyncMock(return_value=True)),
    ):
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            resp = await client.get("/api/v1/health/ready")
    assert resp.status_code == 503
    assert resp.json() == {
        "status": "not_ready",
        "checks": {"database": "unavailable", "valkey": "ok"},
    }
    assert "db password leaked" not in resp.text
