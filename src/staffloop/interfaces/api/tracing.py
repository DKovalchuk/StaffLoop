"""Request and correlation identifiers at the HTTP boundary (SPEC/20, SPEC/04 x-tracing).

The identifiers are opaque: they carry no name, e-mail, medical value, document content,
token or prompt. A client may supply them; they are validated before they are bound to the
request state, the structlog context or a response.
"""

from __future__ import annotations

import re
from collections.abc import Awaitable, Callable
from uuid import NAMESPACE_URL, UUID, uuid4, uuid5

from fastapi import FastAPI, Request, Response
from structlog.contextvars import bind_contextvars, unbind_contextvars

REQUEST_ID_HEADER = "X-Request-ID"
CORRELATION_HEADER = "X-Correlation-ID"
REQUEST_ID_PATTERN = re.compile(r"^[A-Za-z0-9._:-]{8,128}$")
_CORRELATION_PREFIX = "staffloop:correlation:"
_INVALID_CORRELATION_ERROR = {
    "pointer": CORRELATION_HEADER,
    "code": "invalid_format",
    "detail": "X-Correlation-ID must be an RFC 4122 UUID",
}


def request_id_from_header(raw: str | None) -> str:
    """Echo a valid client request id; otherwise generate one (never reject)."""
    if raw is not None and REQUEST_ID_PATTERN.fullmatch(raw):
        return raw
    return uuid4().hex


def parse_correlation_id(raw: str) -> UUID | None:
    """Return the canonical UUID or ``None`` for a malformed header value."""
    candidate = raw.strip()
    try:
        parsed = UUID(candidate)
    except (ValueError, AttributeError):
        return None
    # Reject non-canonical textual forms (braces, urn prefix, 32 bare hex digits).
    return parsed if str(parsed) == candidate.lower() else None


def derive_correlation_id(request_id: str) -> UUID:
    """Derive a stable UUID when the client omits the correlation id."""
    return uuid5(NAMESPACE_URL, f"{_CORRELATION_PREFIX}{request_id}")


def optional_correlation_id(request: Request) -> UUID | None:
    """The correlation id established for this request, if the middleware ran."""
    value = getattr(request.state, "correlation_id", None)
    return value if isinstance(value, UUID) else None


def correlation_id_of(request: Request) -> UUID:
    """Read the request correlation id; fail loudly when the middleware is missing."""
    value = optional_correlation_id(request)
    if value is None:
        raise RuntimeError("tracing middleware did not establish a correlation id")
    return value


def route_template(request: Request) -> str:
    """The matched route template; the raw path may contain a token and is never logged."""
    route = request.scope.get("route")
    path = getattr(route, "path", None)
    return path if isinstance(path, str) and path else "unmatched"


def install_tracing(app: FastAPI) -> None:
    """Install the request-id and correlation-id middleware.

    ``app.middleware`` inserts at the front of the stack, so the second registration is the
    outer one. The order is therefore request id → correlation id → authentication → route,
    as required by SPEC/20 §3.
    """

    @app.middleware("http")
    async def correlation_id_middleware(
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        raw = request.headers.get(CORRELATION_HEADER)
        supplied = parse_correlation_id(raw) if raw is not None else None
        invalid = raw is not None and supplied is None
        correlation_id = (
            supplied if supplied is not None else derive_correlation_id(request.state.request_id)
        )
        request.state.correlation_id = correlation_id
        bind_contextvars(correlation_id=str(correlation_id))
        response: Response
        try:
            if invalid:
                from staffloop.interfaces.api.errors import problem

                response = problem(
                    request,
                    code="validation_failed",
                    status=400,
                    detail="invalid correlation id header",
                    errors=[_INVALID_CORRELATION_ERROR],
                )
            else:
                response = await call_next(request)
        finally:
            unbind_contextvars("correlation_id")
        response.headers[CORRELATION_HEADER] = str(correlation_id)
        return response

    @app.middleware("http")
    async def request_id_middleware(
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        request_id = request_id_from_header(request.headers.get(REQUEST_ID_HEADER))
        request.state.request_id = request_id
        unbind_contextvars("request_id", "correlation_id")
        bind_contextvars(request_id=request_id)
        try:
            response = await call_next(request)
        finally:
            unbind_contextvars("request_id", "correlation_id")
        response.headers[REQUEST_ID_HEADER] = request_id
        return response
