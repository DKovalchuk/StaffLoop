"""Locale preference endpoint used by the instant language switcher."""

from __future__ import annotations

import hmac
from typing import Annotated

from fastapi import APIRouter, Form, Request, Response

from staffloop.application.identity.authenticate import SessionContext
from staffloop.application.identity.preferences import (
    SUPPORTED_LOCALES,
    SetPreferredLocale,
)
from staffloop.application.ports.identity import ApplicationError, AuthenticationFailed
from staffloop.interfaces.web.pages import ClockDep, CurrentDep, UowDep

router = APIRouter(tags=["web"], include_in_schema=False)


def _csrf_ok(request: Request, current: SessionContext | None, token: str) -> bool:
    token = token or request.headers.get("X-CSRF-Token", "")
    if not token or current is None:
        return current is None
    codec = request.app.state.tokens
    return hmac.compare_digest(codec.token_hash(token), current.session.csrf_hash)


@router.post("/ui/locale", name="set_locale")
def set_locale(
    request: Request,
    current: CurrentDep,
    clock: ClockDep,
    uow: UowDep,
    locale: Annotated[str, Form()] = "",
    csrf: Annotated[str, Form(alias="_csrf")] = "",
) -> Response:
    if locale not in SUPPORTED_LOCALES:
        raise ApplicationError("invalid_locale", status=422)
    if not _csrf_ok(request, current, csrf):
        raise AuthenticationFailed("csrf_failed", status=403)
    if current is not None:
        SetPreferredLocale(uow, clock=clock).execute(
            actor_user_id=current.profile.user_id,
            locale=locale,
            request_id=request.state.request_id,
        )
    response = Response(status_code=204)
    response.set_cookie(
        "sl_locale",
        locale,
        max_age=365 * 24 * 3600,
        path="/",
        httponly=False,
        samesite="lax",
        secure=request.url.scheme == "https",
    )
    response.headers["Vary"] = "HX-Request, Accept"
    response.headers["Cache-Control"] = "no-store"
    response.headers["Content-Language"] = locale
    return response
