from __future__ import annotations

import json
import logging
import uuid

import httpx
import pytest
import structlog
from fastapi import FastAPI

from app.core.errors import NotFoundError, register_exception_handlers
from app.core.logging import correlation_id_ctx, log_correlation_id, redact_sensitive_processor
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


async def test_json_logs_exclude_client_values_and_dependency_diagnostics(json_logging):
    app = FastAPI()
    app.add_middleware(RequestContextMiddleware)
    register_exception_handlers(app)
    markers = (
        "raw-document-path-secret",
        "private-query-marker",
        "opaque-header-secret",
        "exception-credential-marker",
        "private-filename-marker",
        "raw-prompt-marker",
        "dependency-parameter-marker",
        "password-value-marker",
    )

    @app.get("/documents/{document_id}")
    async def fail(document_id: str) -> None:
        structlog.get_logger("app.test").info(
            "safe_event",
            metadata=(
                {
                    "original_filename": markers[4],
                    "prompt": markers[5],
                    "password": markers[7],
                    "status": "safe",
                },
            ),
        )
        logging.getLogger("httpx").error("Local URL with credentials: %s", markers[6])
        raise RuntimeError(markers[3])

    transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.get(
            f"/documents/{markers[0]}",
            params={"query": markers[1]},
            headers={CORRELATION_HEADER: markers[2]},
        )
        assert resp.status_code == 500
        assert resp.headers[CORRELATION_HEADER] == markers[2]
        assert (await client.get(f"/other/{markers[0]}")).status_code == 404
    assert correlation_id_ctx.get() is None

    try:
        raise RuntimeError(markers[3])
    except RuntimeError:
        logging.getLogger("uvicorn.error").exception("Private data: %s", markers[6])
    logging.getLogger("uvicorn.access").info("GET /?q=%s", markers[1])
    text = json_logging.getvalue()
    assert all(marker not in text for marker in markers)
    records = [json.loads(line) for line in text.splitlines()]
    request = next(
        row for row in records if row["event"] == "http_request" and row["status_code"] == 500
    )
    assert request["route"] == "/documents/{document_id}"
    assert request["correlation_id"] == log_correlation_id(markers[2])
    assert uuid.UUID(request["correlation_id"])
    error = next(row for row in records if row["event"] == "unhandled_exception")
    assert (
        error["error_type"] == "RuntimeError"
        and error["correlation_id"] == request["correlation_id"]
    )
    assert any(row.get("route") == "<unmatched>" for row in records)
    assert any(
        row.get("logger") == "uvicorn.error" and row["error_type"] == "RuntimeError"
        for row in records
    )
    assert not any(row.get("logger") == "uvicorn.access" for row in records)
