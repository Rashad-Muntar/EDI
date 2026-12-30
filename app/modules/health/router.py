from __future__ import annotations

import asyncio
from collections.abc import Awaitable
from typing import Literal, cast

from fastapi import APIRouter, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from redis.asyncio import Redis

from app.core.config import get_settings
from app.core.logging import get_logger
from app.db.session import check_database_connection

router = APIRouter(prefix="/health", tags=["Health"])
logger = get_logger("app.health")


class LivenessResponse(BaseModel):
    status: Literal["ok"] = "ok"


class ReadinessResponse(BaseModel):
    status: Literal["ready", "not_ready"]
    checks: dict[str, Literal["ok", "unavailable"]]


async def _check_valkey(url: str) -> bool:
    client = Redis.from_url(url, socket_connect_timeout=2, socket_timeout=2)
    try:
        pong = await cast(Awaitable[bool], client.ping())
        return bool(pong)
    finally:
        await client.aclose()


@router.get("/live", response_model=LivenessResponse, status_code=status.HTTP_200_OK)
async def liveness() -> LivenessResponse:
    """Simple liveness probe with no dependency checks or secret leakage."""
    return LivenessResponse(status="ok")


@router.get(
    "/ready",
    response_model=ReadinessResponse,
    responses={503: {"model": ReadinessResponse}},
)
async def readiness() -> JSONResponse:
    """Readiness probe verifying PostgreSQL and Valkey connectivity."""
    settings = get_settings()
    timeout = settings.health_check_timeout_seconds
    checks: dict[str, Literal["ok", "unavailable"]] = {}

    try:
        await asyncio.wait_for(check_database_connection(), timeout=timeout)
        checks["database"] = "ok"
    except Exception as exc:
        logger.warning(
            "readiness_check_failed",
            dependency="database",
            error_type=type(exc).__name__,
        )
        checks["database"] = "unavailable"

    try:
        ok = await asyncio.wait_for(_check_valkey(settings.valkey_url), timeout=timeout)
        checks["valkey"] = "ok" if ok else "unavailable"
    except Exception as exc:
        logger.warning("readiness_check_failed", dependency="valkey", error_type=type(exc).__name__)
        checks["valkey"] = "unavailable"

    all_ready = all(state == "ok" for state in checks.values())
    payload = ReadinessResponse(
        status="ready" if all_ready else "not_ready",
        checks=checks,
    )
    return JSONResponse(
        status_code=status.HTTP_200_OK if all_ready else status.HTTP_503_SERVICE_UNAVAILABLE,
        content=payload.model_dump(),
    )
