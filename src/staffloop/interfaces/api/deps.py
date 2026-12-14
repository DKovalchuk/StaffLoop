"""Request-scoped dependencies: session authentication, CSRF, idempotency header.

The composition root (``bootstrap.app``) builds the adapters once and stores them on
``app.state``; these providers only read them, so the interfaces layer never constructs an
adapter itself.
"""

from __future__ import annotations

import hashlib
import hmac
import ipaddress
import json
import re
from collections.abc import Mapping
from typing import Annotated, Any
from urllib.parse import urlsplit

from fastapi import Depends, Request

from staffloop.application.identity.authenticate import AuthenticateSession, SessionContext
from staffloop.application.ports.identity import (
    ApplicationError,
    AuthenticationFailed,
    SessionTokenCodec,
    UnitOfWorkFactory,
)

SESSION_COOKIE = "sl_session"
IDEMPOTENCY_HEADER = "Idempotency-Key"
_IDEMPOTENCY_PATTERN = re.compile(r"^[A-Za-z0-9._:-]{8,128}$")


def get_settings(request: Request) -> Any:
    return request.app.state.settings


def get_clock(request: Request) -> Any:
    clock = request.app.state.clock
    if clock is None:
        raise ApplicationError("database_unavailable", status=503)
    return clock


def get_tokens(request: Request) -> SessionTokenCodec:
    return request.app.state.tokens


def get_identity_provider(request: Request) -> Any:
    """Tier-0 has one local provider; external providers are schema-ready only."""
    return request.app.state.identity_providers["local"]


def get_policies(request: Request) -> Any:
    policies = request.app.state.policies
    if policies is None:
        raise ApplicationError("database_unavailable", status=503)
    return policies


def get_uow_factory(request: Request) -> UnitOfWorkFactory:
    factory = request.app.state.uow_factory
    if factory is None:
        raise ApplicationError("database_unavailable", status=503)
    return factory


def session_now(request: Request, clock: object) -> Any:
    """In demo mode the session lifetime follows real time, not the virtual clock."""
    if get_settings(request).demo_mode:
        real_clock = getattr(request.app.state, "real_clock", None)
        if real_clock is not None:
            return real_clock.now()
    return clock.now()  # type: ignore[attr-defined]


def get_session_context(
    request: Request,
    clock: Annotated[Any, Depends(get_clock)],
    tokens: Annotated[SessionTokenCodec, Depends(get_tokens)],
    uow_factory: Annotated[UnitOfWorkFactory, Depends(get_uow_factory)],
) -> SessionContext:
    use_case = AuthenticateSession(
        uow_factory,
        tokens=tokens,
        demo_mode=bool(get_settings(request).demo_mode),
    )
    context = use_case.execute(
        cookie_value=request.cookies.get(SESSION_COOKIE),
        now=session_now(request, clock),
        request_id=getattr(request.state, "request_id", None),
        profile_now=clock.now() if get_settings(request).demo_mode else None,
    )
    request.state.actor_id = str(context.profile.user_id)
    return context


CurrentSession = Annotated[SessionContext, Depends(get_session_context)]


def get_optional_session_context(
    request: Request,
    clock: Annotated[Any, Depends(get_clock)],
    tokens: Annotated[SessionTokenCodec, Depends(get_tokens)],
    uow_factory: Annotated[UnitOfWorkFactory, Depends(get_uow_factory)],
) -> SessionContext | None:
    """The session when a cookie is present; tokenized reads must reach anonymous callers."""
    try:
        return get_session_context(request, clock=clock, tokens=tokens, uow_factory=uow_factory)
    except AuthenticationFailed as exc:
        if exc.code == "user_disabled":
            raise
        return None


OptionalSession = Annotated[SessionContext | None, Depends(get_optional_session_context)]


def require_csrf(request: Request, current: CurrentSession) -> None:
    """Validate the CSRF token and, when present, the browser origin."""
    header = request.headers.get("X-CSRF-Token")
    if not header:
        raise AuthenticationFailed("csrf_failed", status=403)
    tokens: SessionTokenCodec = request.app.state.tokens
    if not hmac.compare_digest(tokens.token_hash(header), current.session.csrf_hash):
        raise AuthenticationFailed("csrf_failed", status=403)
    _check_origin(request)


def _check_origin(request: Request) -> None:
    origin = request.headers.get("origin") or request.headers.get("referer")
    if not origin:
        return
    parsed = urlsplit(origin)
    base = request.base_url
    if (parsed.scheme, parsed.netloc) != (base.scheme, base.netloc):
        raise AuthenticationFailed("csrf_failed", status=403)


def require_idempotency_key(request: Request) -> str:
    """Require a syntactically valid idempotency key on every admin mutation."""
    value = request.headers.get(IDEMPOTENCY_HEADER)
    if value is None or not _IDEMPOTENCY_PATTERN.match(value):
        raise ApplicationError("invalid_idempotency_key", status=400)
    return value


IdempotencyKey = Annotated[str, Depends(require_idempotency_key)]
CsrfProtected = Annotated[None, Depends(require_csrf)]


def client_ip(request: Request) -> str | None:
    if request.client is None:
        return None
    try:
        return str(ipaddress.ip_address(request.client.host))
    except ValueError:
        return None


def user_agent(request: Request) -> str | None:
    return request.headers.get("user-agent")


def canonical_request_hash(method: str, path: str, body: Mapping[str, Any]) -> str:
    """SHA-256 over the method, path, and canonical JSON body (SPEC/04 x-idempotency)."""
    material = json.dumps(
        {"method": method, "path": path, "body": body},
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    )
    return hashlib.sha256(material.encode("utf-8")).hexdigest()
