"""RFC 7807 problem details for every domain/application failure.

The ``code`` is stable and English; UI and agents localize by code (SPEC/04_API.yaml
``x-conventions.localization``). The detail is diagnostic English and is not a localized
user string.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any
from uuid import uuid4

import structlog
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError

from staffloop.application.ports.identity import (
    ApplicationError,
    AuthenticationFailed,
    RateLimited,
)
from staffloop.application.ports.platform import IdempotencyConflict
from staffloop.domain.identity_access.access import AuthorizationDenied
from staffloop.domain.shared.errors import (
    ConcurrencyConflict,
    DomainError,
    InvalidTransition,
    InvariantViolation,
)


def request_id_of(request: Request) -> str:
    return getattr(request.state, "request_id", None) or uuid4().hex


def problem(
    request: Request,
    *,
    code: str,
    status: int,
    detail: str | None = None,
    errors: Sequence[Mapping[str, Any]] | None = None,
    extra: Mapping[str, Any] | None = None,
) -> JSONResponse:
    body: dict[str, Any] = {
        "type": f"urn:staffloop:problem:{code}",
        "title": code.replace("_", " ").title(),
        "status": status,
        "code": code,
        "detail": detail or code.replace("_", " "),
        "instance": request.url.path,
        "request_id": request_id_of(request),
    }
    if errors:
        body["errors"] = errors
    if extra:
        body.update(extra)
    return JSONResponse(
        status_code=status,
        content=body,
        media_type="application/problem+json",
        headers={"X-Request-ID": body["request_id"]},
    )


def _status_for(exc: DomainError) -> tuple[str, int]:
    if isinstance(exc, (AuthenticationFailed, AuthorizationDenied, ApplicationError)):
        return exc.code, int(getattr(exc, "status", 403))
    if isinstance(exc, IdempotencyConflict):
        return exc.code, 409
    if isinstance(exc, RateLimited):
        return exc.code, 429
    if isinstance(exc, ConcurrencyConflict):
        return "version_mismatch", 409
    if isinstance(exc, InvalidTransition):
        return "state_conflict", 409
    if isinstance(exc, InvariantViolation):
        return "validation_failed", 422
    return "state_conflict", 409


def install_error_handlers(app: FastAPI) -> None:
    """Register the problem-detail handlers on the application."""

    @app.exception_handler(DomainError)
    async def domain_error_handler(request: Request, exc: DomainError) -> JSONResponse:
        code, status = _status_for(exc)
        response = problem(request, code=code, status=status, detail=exc.code)
        if isinstance(exc, RateLimited):
            response.headers["Retry-After"] = str(exc.retry_after)
            response.headers["RateLimit-Remaining"] = "0"
        return response

    @app.exception_handler(SQLAlchemyError)
    async def database_error_handler(request: Request, exc: SQLAlchemyError) -> JSONResponse:
        return problem(
            request,
            code="internal_error",
            status=500,
            detail="database operation failed",
        )

    @app.exception_handler(Exception)
    async def unhandled_error_handler(request: Request, exc: Exception) -> JSONResponse:
        structlog.get_logger().exception(
            "unhandled_error",
            request_id=request_id_of(request),
            path=request.url.path,
            error_type=type(exc).__name__,
        )
        return problem(
            request,
            code="internal_error",
            status=500,
            detail="unhandled server error",
        )

    @app.exception_handler(RequestValidationError)
    async def validation_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
        errors = [
            {
                "pointer": "/" + ".".join(str(part) for part in error.get("loc", ())[1:]),
                "code": str(error.get("type", "validation_failed")),
                "detail": str(error.get("msg", "invalid value")),
            }
            for error in exc.errors()
        ]
        return problem(
            request,
            code="validation_failed",
            status=422,
            detail="request validation failed",
            errors=errors,
        )
