"""Structured JSON logging (SPEC/08, docs/engineering/OBSERVABILITY.md).

One JSON object per stdout line. The timestamp comes from the application clock, not the wall
clock, and the renderer is JSON unless an operator explicitly opts into pretty output for a
local development run. Configuration is idempotent because ``create_app`` runs many times in
the test suite.
"""

from __future__ import annotations

import logging
import sys
from collections.abc import Awaitable, Callable
from datetime import UTC
from time import perf_counter
from typing import Any

import structlog
from fastapi import FastAPI, Request, Response
from sqlalchemy import text
from sqlalchemy.engine import Engine
from structlog.types import EventDict, Processor, WrappedLogger

from staffloop.bootstrap.settings import Settings
from staffloop.core.clock import Clock
from staffloop.interfaces.api.tracing import route_template

_LEVELS = logging.getLevelNamesMapping()
_HANDLER_MARKER = "_staffloop_json_handler"


def _enrich(settings: Settings, clock_provider: Callable[[], Clock]) -> Processor:
    def add_fields(logger: WrappedLogger, method_name: str, event_dict: EventDict) -> EventDict:
        instant = clock_provider().now().astimezone(UTC)
        event_dict["timestamp"] = instant.isoformat().replace("+00:00", "Z")
        event_dict.setdefault("version", settings.app_version)
        event_dict.setdefault("service", settings.app_name)
        event_dict.setdefault("environment", settings.app_env)
        return event_dict

    return add_fields


def _enable_staffloop_loggers() -> None:
    """Undo Alembic's ``fileConfig`` disabling loggers created by earlier test apps."""
    for name, candidate in logging.Logger.manager.loggerDict.items():
        if name.startswith("staffloop") and isinstance(candidate, logging.Logger):
            candidate.disabled = False


def configure_logging(settings: Settings, clock_provider: Callable[[], Clock]) -> None:
    """Configure structlog and the stdlib bridge; safe to call repeatedly."""
    level = _LEVELS.get(settings.log_level.upper(), logging.INFO)
    shared: list[Processor] = [
        structlog.contextvars.merge_contextvars,
        structlog.processors.add_log_level,
        structlog.processors.format_exc_info,
        _enrich(settings, clock_provider),
    ]
    renderer: Processor = (
        structlog.dev.ConsoleRenderer(colors=False)
        if settings.log_format == "pretty"
        else structlog.processors.JSONRenderer()
    )
    structlog.configure(
        processors=[*shared, structlog.stdlib.ProcessorFormatter.wrap_for_formatter],
        wrapper_class=structlog.make_filtering_bound_logger(level),
        logger_factory=structlog.stdlib.LoggerFactory(),
        cache_logger_on_first_use=False,
    )
    formatter = structlog.stdlib.ProcessorFormatter(
        foreign_pre_chain=shared,
        processors=[structlog.stdlib.ProcessorFormatter.remove_processors_meta, renderer],
    )
    root = logging.getLogger()
    for handler in list(root.handlers):
        if getattr(handler, _HANDLER_MARKER, False):
            root.removeHandler(handler)
    handler = logging.StreamHandler(sys.stdout)
    setattr(handler, _HANDLER_MARKER, True)
    handler.setFormatter(formatter)
    root.addHandler(handler)
    root.setLevel(level)
    _enable_staffloop_loggers()
    # Uvicorn's text handlers and access log are replaced by the request log below.
    for name in ("uvicorn", "uvicorn.error", "uvicorn.access"):
        uvicorn_logger = logging.getLogger(name)
        uvicorn_logger.handlers.clear()
        uvicorn_logger.propagate = True
    logging.getLogger("uvicorn.access").disabled = True


def _migration_head(engine: Engine | None) -> str:
    if engine is None:
        return "unknown"
    try:
        with engine.connect() as connection:
            revision = connection.execute(
                text("SELECT version_num FROM alembic_version")
            ).scalar_one_or_none()
    except Exception:  # pragma: no cover - startup must survive an unavailable database
        return "unknown"
    return str(revision) if revision else "unknown"


def log_startup(app: FastAPI) -> None:
    """Emit the one startup record with build, policy and schema identity."""
    settings: Settings = app.state.settings
    policies = getattr(app.state, "policies", None)
    versions = (
        [f"{document.policy_id}@{document.version}" for document in policies.documents()]
        if policies is not None
        else []
    )
    structlog.get_logger("staffloop.startup").info(
        "application startup",
        action="app.startup",
        outcome="success",
        duration_ms=0,
        error_code=None,
        actor_id=None,
        version=settings.app_version,
        git_sha=settings.git_sha,
        offline=settings.offline,
        ai=settings.ai_status,
        policy_versions=versions,
        migration_head=_migration_head(getattr(app.state, "engine", None)),
        # Tier-0 has no in-process scheduler; report the real state, not an assumption.
        scheduler_enabled=False,
    )


def _request_fields(
    request: Request, *, status_code: int, outcome: str, error_code: str | None, elapsed: float
) -> dict[str, Any]:
    request_id = getattr(request.state, "request_id", None)
    correlation_id = getattr(request.state, "correlation_id", None)
    return {
        "action": "http.request",
        "outcome": outcome,
        "duration_ms": round(elapsed * 1000, 3),
        "error_code": error_code,
        "actor_id": getattr(request.state, "actor_id", None),
        "request_id": request_id,
        "correlation_id": str(correlation_id) if correlation_id is not None else None,
        "trace_id": request_id,
        "method": request.method,
        "route": route_template(request),
        "status_code": status_code,
    }


def install_request_logging(app: FastAPI) -> None:
    """Emit exactly one request log after tracing has bound the identifiers."""

    @app.middleware("http")
    async def request_log_middleware(
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        started = perf_counter()
        status_code: int = 500
        error_code: str | None = "internal_error"
        outcome = "failed"
        try:
            response = await call_next(request)
            status_code = response.status_code
            error_code = getattr(request.state, "error_code", None)
            if status_code >= 500:
                error_code = error_code or "internal_error"
            elif status_code >= 400:
                error_code = error_code or f"http_{status_code}"
                outcome = "rejected"
            else:
                outcome, error_code = "success", None
            return response
        finally:
            fields = _request_fields(
                request,
                status_code=status_code,
                outcome=outcome,
                error_code=error_code,
                elapsed=perf_counter() - started,
            )
            logger = structlog.get_logger("staffloop.request")
            if outcome == "failed":
                logger.error("http.request", **fields)
            elif outcome == "rejected":
                logger.warning("http.request", **fields)
            else:
                logger.info("http.request", **fields)
