from __future__ import annotations

import httpx
import pytest
from fastapi import FastAPI

from app.core.errors import NotFoundError, register_exception_handlers
from app.core.logging import redact_sensitive_processor
from app.core.middleware import CORRELATION_HEADER, RequestContextMiddleware


def test_redact_sensitive_processor_masks_secrets() -> None:
    payload = {
        "event": "auth_attempt",
        "password": "super-secret-password",
        "nested": {
            "access_token": "jwt.value.here",
            "safe_field": "ok",
        },
        "items": [{"authorization": "Bearer abc", "name": "doc"}],
    }
    redacted = redact_sensitive_processor(None, "info", payload)
    assert redacted["password"] == "[REDACTED]"
    assert redacted["nested"]["access_token"] == "[REDACTED]"
    assert redacted["nested"]["safe_field"] == "ok"
    assert redacted["items"][0]["authorization"] == "[REDACTED]"
    assert redacted["items"][0]["name"] == "doc"


@pytest.mark.asyncio
async def test_error_envelope_and_correlation_id() -> None:
    app = FastAPI()
    app.add_middleware(RequestContextMiddleware)
    register_exception_handlers(app)

    @app.get("/boom-app")
    async def boom_app() -> None:
        raise NotFoundError("Item missing.")

    @app.get("/boom-unexpected")
    async def boom_unexpected() -> None:
        raise RuntimeError("secret db stack trace")

    transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.get("/boom-app", headers={CORRELATION_HEADER: "cid-123"})
        assert resp.status_code == 404
        assert resp.headers[CORRELATION_HEADER] == "cid-123"
        assert resp.headers["X-Content-Type-Options"] == "nosniff"
        assert resp.json() == {
            "error": {
                "code": "NOT_FOUND",
                "message": "Item missing.",
                "correlation_id": "cid-123",
                "details": None,
            }
        }

        resp500 = await client.get("/boom-unexpected")
        assert resp500.status_code == 500
        body = resp500.json()
        assert body["error"]["code"] == "INTERNAL_ERROR"
        assert "secret db stack trace" not in resp500.text
        assert body["error"]["correlation_id"] == resp500.headers[CORRELATION_HEADER]
