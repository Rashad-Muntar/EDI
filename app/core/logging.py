from __future__ import annotations

import logging
import re
import sys
import uuid
from collections.abc import Iterator, Mapping, MutableMapping
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any

import structlog

correlation_id_ctx: ContextVar[str | None] = ContextVar("correlation_id", default=None)
JOB_CORRELATION_HEADER = "edi_correlation_id"

_SENSITIVE_KEY_PATTERN = re.compile(
    r"(password|passwd|secret|token|authorization|cookie|api[_-]?key|credential|email|"
    r"filename|storage_(?:key|path|url|ref)|document_(?:content|text)|source_text|passage|"
    r"(?:^|_)(?:prompt|question|answer|query|headers|body|content|text|url|dsn|connection_string)(?:$|_))",
    re.IGNORECASE,
)
_REDACTED = "[REDACTED]"


def _redact_mapping(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            k: (_REDACTED if _SENSITIVE_KEY_PATTERN.search(str(k)) else _redact_mapping(v))
            for k, v in value.items()
        }
    if isinstance(value, (list, tuple)):
        return [_redact_mapping(item) for item in value]
    return value


def redact_sensitive_processor(
    logger: Any, method_name: str, event_dict: dict[str, Any]
) -> dict[str, Any]:
    """Ensure passwords, tokens, cookies, and secrets never appear in structured logs."""
    return {
        k: (_REDACTED if _SENSITIVE_KEY_PATTERN.search(str(k)) else _redact_mapping(v))
        for k, v in event_dict.items()
    }


def inject_correlation_id(
    logger: Any, method_name: str, event_dict: dict[str, Any]
) -> dict[str, Any]:
    cid = correlation_id_ctx.get()
    if cid and "correlation_id" not in event_dict:
        event_dict["correlation_id"] = cid
    return event_dict


def log_correlation_id(value: str) -> str:
    """Keep UUIDs searchable and avoid recording arbitrary client header values."""
    try:
        parsed = str(uuid.UUID(value))
        if parsed == value.lower():
            return parsed
    except ValueError:
        pass
    return str(uuid.uuid5(uuid.NAMESPACE_OID, value))


def job_log_headers(job_id: uuid.UUID) -> dict[str, str]:
    return {JOB_CORRELATION_HEADER: correlation_id_ctx.get() or str(job_id)}


@contextmanager
def job_log_context(job_id: uuid.UUID, headers: Mapping[str, Any] | None) -> Iterator[None]:
    incoming = headers.get(JOB_CORRELATION_HEADER) if headers else None
    correlation_id = str(job_id)
    if isinstance(incoming, str) and len(incoming) <= 128:
        correlation_id = log_correlation_id(incoming)
    token = correlation_id_ctx.set(correlation_id)
    try:
        with structlog.contextvars.bound_contextvars(job_id=str(job_id)):
            yield
    finally:
        correlation_id_ctx.reset(token)


def _remove_exception_text(
    logger: Any, method_name: str, event_dict: dict[str, Any]
) -> dict[str, Any]:
    exc_info = event_dict.pop("exc_info", None)
    event_dict.pop("stack_info", None)
    if isinstance(exc_info, tuple) and exc_info[0] is not None:
        event_dict.setdefault("error_type", exc_info[0].__name__)
    return event_dict


def _safe_runtime_log(
    logger: Any, method_name: str, event_dict: MutableMapping[str, Any]
) -> MutableMapping[str, Any]:
    # Third-party messages can embed URLs, SQL parameters, or exception values.
    record = event_dict["_record"]
    event_dict["event"] = "runtime_log"
    event_dict["operation"] = record.funcName
    return event_dict


def configure_logging(log_level: str = "INFO") -> None:
    """Configure structured JSON logging via structlog."""
    shared_processors: list[Any] = [
        structlog.contextvars.merge_contextvars,
        inject_correlation_id,
        _remove_exception_text,
        redact_sensitive_processor,
        structlog.stdlib.add_log_level,
        structlog.stdlib.add_logger_name,
        structlog.processors.TimeStamper(fmt="iso", utc=True),
    ]

    structlog.configure(
        processors=[
            *shared_processors,
            structlog.stdlib.ProcessorFormatter.wrap_for_formatter,
        ],
        wrapper_class=structlog.make_filtering_bound_logger(
            getattr(logging, log_level.upper(), logging.INFO)
        ),
        logger_factory=structlog.stdlib.LoggerFactory(),
        cache_logger_on_first_use=True,
    )

    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(
        structlog.stdlib.ProcessorFormatter(
            use_get_message=False,
            foreign_pre_chain=[_safe_runtime_log, *shared_processors],
            processors=[
                structlog.stdlib.ProcessorFormatter.remove_processors_meta,
                structlog.processors.JSONRenderer(),
            ],
        )
    )
    root_logger = logging.getLogger()
    root_logger.handlers = [handler]
    root_logger.setLevel(getattr(logging, log_level.upper(), logging.INFO))
    for name in ("uvicorn", "uvicorn.error", "celery", "celery.task", "celery.redirected"):
        runtime_logger = logging.getLogger(name)
        runtime_logger.handlers.clear()
        runtime_logger.propagate = True
    # The application logs a route template. The duplicate Uvicorn log includes the raw URL.
    logging.getLogger("uvicorn.access").disabled = True


def get_logger(name: str = "app") -> structlog.stdlib.BoundLogger:
    return structlog.get_logger(name)
