from __future__ import annotations

import time
import uuid
from collections.abc import Awaitable, Callable

from fastapi import Request, Response
from starlette.middleware.base import BaseHTTPMiddleware

from app.core.logging import correlation_id_ctx, get_logger, log_correlation_id

logger = get_logger("app.http")

CORRELATION_HEADER = "X-Correlation-ID"
HTTP_METHODS = {"GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS", "TRACE", "CONNECT"}


def request_log_fields(request: Request) -> dict[str, str]:
    route = request.scope.get("route")
    return {
        "route": getattr(route, "path", "<unmatched>"),
        "method": request.method if request.method in HTTP_METHODS else "OTHER",
    }


class RequestContextMiddleware(BaseHTTPMiddleware):
    """Attach correlation IDs, emit structured access logs, and set security headers."""

    async def dispatch(
        self,
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        incoming = request.headers.get(CORRELATION_HEADER)
        cid = incoming if incoming and len(incoming) <= 128 else str(uuid.uuid4())
        request.state.correlation_id = cid
        request.state.log_correlation_id = log_correlation_id(cid)

        token = correlation_id_ctx.set(request.state.log_correlation_id)
        start = time.perf_counter()
        status_code = 500
        try:
            response = await call_next(request)
            status_code = response.status_code
        finally:
            logger.info(
                "http_request",
                **request_log_fields(request),
                status_code=status_code,
                duration_ms=round((time.perf_counter() - start) * 1000, 2),
            )
            correlation_id_ctx.reset(token)

        response.headers[CORRELATION_HEADER] = cid
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"

        return response
