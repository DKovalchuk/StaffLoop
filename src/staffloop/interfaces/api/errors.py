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
from fastapi.responses import JSONResponse, RedirectResponse, Response
from sqlalchemy.exc import SQLAlchemyError
from starlette.exceptions import HTTPException as StarletteHTTPException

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
from staffloop.interfaces.api.tracing import (
    CORRELATION_HEADER,
    optional_correlation_id,
    route_template,
)


def request_id_of(request: Request) -> str:
    return getattr(request.state, "request_id", None) or uuid4().hex


_API_PREFIXES = ("/api/", "/healthz", "/readyz", "/metrics")


def wants_html(request: Request) -> bool:
    """HTML errors are rendered for browser pages, never for the JSON API or ops probes."""
    path = request.url.path
    if path.startswith(_API_PREFIXES):
        return False
    accept = request.headers.get("accept", "")
    if "text/html" in accept:
        return True
    return accept in {"", "*/*"}


def html_error_response(
    request: Request, *, code: str, status: int, retry_after: int | None = None
) -> Response:
    request.state.error_code = code
    from staffloop.interfaces.web.errors import html_error

    try:
        return html_error(request, code=code, status=status, retry_after=retry_after)
    except Exception:
        return problem(request, code=code, status=status)


def _login_redirect(request: Request) -> Response:
    from urllib.parse import quote

    target = (
        f"/auth/login?next={quote(request.url.path)}"
        if request.method == "GET"
        else "/auth/login?expired=1"
    )
    if request.headers.get("HX-Request") == "true":
        return Response(status_code=401, headers={"HX-Redirect": target})
    return RedirectResponse(target, status_code=303)


def problem(
    request: Request,
    *,
    code: str,
    status: int,
    detail: str | None = None,
    errors: Sequence[Mapping[str, Any]] | None = None,
    extra: Mapping[str, Any] | None = None,
) -> JSONResponse:
    request.state.error_code = code
    body: dict[str, Any] = {
        "type": f"urn:staffloop:problem:{code}",
        "title": code.replace("_", " ").title(),
        "status": status,
        "code": code,
        "detail": detail or code.replace("_", " "),
        "instance": request.url.path,
        "request_id": request_id_of(request),
    }
    correlation_id = optional_correlation_id(request)
    if correlation_id is not None:
        body["correlation_id"] = str(correlation_id)
    if errors:
        body["errors"] = errors
    if extra:
        body.update(extra)
    headers = {"X-Request-ID": body["request_id"]}
    if correlation_id is not None:
        headers[CORRELATION_HEADER] = str(correlation_id)
    return JSONResponse(
        status_code=status,
        content=body,
        media_type="application/problem+json",
        headers=headers,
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
    async def domain_error_handler(request: Request, exc: DomainError) -> Response:
        code, status = _status_for(exc)
        if wants_html(request):
            if status == 401:
                return _login_redirect(request)
            if status == 403 and code in {"authentication_required", "session_expired"}:
                return _login_redirect(request)
            return html_error_response(
                request,
                code=code,
                status=status,
                retry_after=exc.retry_after if isinstance(exc, RateLimited) else None,
            )
        response = problem(request, code=code, status=status, detail=exc.code)
        if isinstance(exc, RateLimited):
            response.headers["Retry-After"] = str(exc.retry_after)
            response.headers["RateLimit-Remaining"] = "0"
        return response

    @app.exception_handler(SQLAlchemyError)
    async def database_error_handler(request: Request, exc: SQLAlchemyError) -> Response:
        if wants_html(request):
            return html_error_response(request, code="internal_error", status=500)
        return problem(
            request,
            code="internal_error",
            status=500,
            detail="database operation failed",
        )

    @app.exception_handler(Exception)
    async def unhandled_error_handler(request: Request, exc: Exception) -> Response:
        correlation_id = optional_correlation_id(request)
        structlog.get_logger().exception(
            "unhandled_error",
            request_id=request_id_of(request),
            correlation_id=str(correlation_id) if correlation_id is not None else None,
            route=route_template(request),
            error_type=type(exc).__name__,
        )
        if wants_html(request):
            return html_error_response(request, code="internal_error", status=500)
        return problem(
            request,
            code="internal_error",
            status=500,
            detail="unhandled server error",
        )

    @app.exception_handler(StarletteHTTPException)
    async def http_error_handler(request: Request, exc: StarletteHTTPException) -> Response:
        if wants_html(request):
            return html_error_response(
                request,
                code="not_found" if exc.status_code == 404 else "http_error",
                status=exc.status_code,
            )
        request.state.error_code = "not_found" if exc.status_code == 404 else "http_error"
        return JSONResponse(
            {"detail": exc.detail},
            status_code=exc.status_code,
            headers=dict(getattr(exc, "headers", None) or {}),
        )

    @app.exception_handler(RequestValidationError)
    async def validation_handler(request: Request, exc: RequestValidationError) -> Response:
        errors = [
            {
                "pointer": "/" + ".".join(str(part) for part in error.get("loc", ())[1:]),
                "code": str(error.get("type", "validation_failed")),
                "detail": str(error.get("msg", "invalid value")),
            }
            for error in exc.errors()
        ]
        if wants_html(request):
            return html_error_response(request, code="validation_failed", status=422)
        return problem(
            request,
            code="validation_failed",
            status=422,
            detail="request validation failed",
            errors=errors,
        )
