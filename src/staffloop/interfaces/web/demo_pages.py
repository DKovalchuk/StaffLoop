"""Demo panel and automation/human ledger (T07 P16)."""

from __future__ import annotations

import hmac
import re
from datetime import datetime
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response

from staffloop.application.administration.demo import (
    ListDemoPersonas,
    ReadDemoLedger,
    ReadDemoState,
    ResetDemo,
    SetDemoClock,
    ToggleDemoUser,
)
from staffloop.application.identity.authenticate import SessionContext
from staffloop.application.ports.identity import ApplicationError, AuthenticationFailed
from staffloop.i18n.formatting import CHISINAU
from staffloop.interfaces.api.deps import canonical_request_hash
from staffloop.interfaces.web.layout import render_page, shell_context
from staffloop.interfaces.web.pages import ClockDep, RequiredDep, UowDep, _ui
from staffloop.interfaces.web.render import render

router = APIRouter(tags=["web"], include_in_schema=False)

_IDEMPOTENCY = re.compile(r"^[A-Za-z0-9._:-]{8,128}$")
_FRAGMENTS = {
    "ledger.entries": "partials/demo/entries.html",
    "ledger.counters": "partials/demo/counters.html",
    "demo.panel": "partials/demo/bar.html",
}


def _csrf_ok(request: Request, current: SessionContext, token: str) -> bool:
    token = token or request.headers.get("X-CSRF-Token", "")
    if not token:
        return False
    codec: Any = request.app.state.tokens
    return hmac.compare_digest(codec.token_hash(token), current.session.csrf_hash)


def _idempotency(value: str, request: Request) -> str:
    value = value or request.headers.get("Idempotency-Key", "")
    if not _IDEMPOTENCY.match(value):
        raise ApplicationError("invalid_idempotency_key", status=400)
    return value


def _require_demo_mode(request: Request) -> None:
    settings = request.app.state.settings
    if not settings.demo_mode or settings.is_prod:
        raise ApplicationError("demo_mode_disabled", status=404)


def demo_context(request: Request, current: SessionContext, ui: Any) -> dict[str, object]:
    settings = request.app.state.settings
    ledger = ReadDemoLedger(
        request.app.state.uow_factory,
        clock=request.app.state.clock,
        demo_mode=settings.demo_mode,
        is_prod=settings.is_prod,
    ).execute(actor_user_id=current.profile.user_id, request_id=request.state.request_id)
    state = ReadDemoState(
        request.app.state.uow_factory,
        clock=request.app.state.clock,
        demo_mode=settings.demo_mode,
        is_prod=settings.is_prod,
    ).execute(
        actor_user_id=current.profile.user_id,
        real_now=request.app.state.real_clock.now(),
    )
    personas = ListDemoPersonas(
        request.app.state.uow_factory,
        clock=request.app.state.clock,
        demo_mode=settings.demo_mode,
        is_prod=settings.is_prod,
    ).execute(actor_user_id=current.profile.user_id)
    return {"ledger": ledger, "demo_state": state, "personas": personas}


@router.get("/demo/ledger", name="demo_ledger", response_class=HTMLResponse)
def demo_ledger(
    request: Request,
    current: RequiredDep,
    clock: ClockDep,
    uow: UowDep,
) -> Response:
    _require_demo_mode(request)
    ui = _ui(request, current)
    fragment = request.query_params.get("fragment")
    if fragment is not None and fragment not in _FRAGMENTS:
        raise ApplicationError("unknown_fragment", status=422)
    context = demo_context(request, current, ui)
    if fragment is not None:
        return render(
            request,
            _FRAGMENTS[fragment],
            shell_context(request, ui, current=current, active="/demo/ledger", **context),
        )
    return render_page(
        request,
        ui,
        "pages/demo_ledger.html",
        current=current,
        active="/demo/ledger",
        context=context,
    )


@router.post("/demo/clock")
def demo_clock(
    request: Request,
    current: RequiredDep,
    clock: ClockDep,
    uow: UowDep,
    now: Annotated[str, Form()] = "",
    offset_seconds: Annotated[str, Form()] = "",
    csrf: Annotated[str, Form(alias="_csrf")] = "",
    idempotency_key: Annotated[str, Form(alias="_idempotency_key")] = "",
) -> Response:
    _require_demo_mode(request)
    if not _csrf_ok(request, current, csrf):
        raise AuthenticationFailed("csrf_failed", status=403)
    _idempotency(idempotency_key, request)
    target: datetime | None = None
    offset: int | None = None
    if now:
        try:
            parsed = datetime.fromisoformat(now)
        except ValueError:
            raise ApplicationError("validation_failed", status=422) from None
        target = parsed.replace(tzinfo=CHISINAU) if parsed.tzinfo is None else parsed
    elif offset_seconds:
        try:
            offset = int(offset_seconds)
        except ValueError:
            raise ApplicationError("validation_failed", status=422) from None
    else:
        offset = 0
    settings = request.app.state.settings
    SetDemoClock(
        uow,
        clock=clock,
        demo_mode=settings.demo_mode,
        is_prod=settings.is_prod,
    ).execute(
        actor_user_id=current.profile.user_id,
        now=target,
        offset_seconds=offset,
        request_id=request.state.request_id,
        real_now=request.app.state.real_clock.now(),
        idempotency_key=idempotency_key,
        request_hash=canonical_request_hash(
            "POST",
            "/demo/clock",
            {"now": now} if now else {"offset_seconds": offset},
        ),
    )
    return RedirectResponse(
        "/demo/ledger?flash=demo_clock",
        status_code=303,
        headers={"HX-Trigger": '{"demo:changed":{}}'},
    )


@router.post("/demo/reset")
def demo_reset_route(
    request: Request,
    current: RequiredDep,
    clock: ClockDep,
    csrf: Annotated[str, Form(alias="_csrf")] = "",
    confirm: Annotated[str, Form()] = "",
    seed_profile: Annotated[str, Form()] = "demo",
    idempotency_key: Annotated[str, Form(alias="_idempotency_key")] = "",
    reason: Annotated[str, Form()] = "",
) -> Response:
    _require_demo_mode(request)
    if not _csrf_ok(request, current, csrf):
        raise AuthenticationFailed("csrf_failed", status=403)
    _idempotency(idempotency_key, request)
    if confirm != "true" or seed_profile != "demo":
        raise ApplicationError("validation_failed", status=422)
    settings = request.app.state.settings
    reset_port = getattr(request.app.state, "demo_reset", None)
    if reset_port is None:
        raise ApplicationError("database_unavailable", status=503)
    ResetDemo(
        request.app.state.uow_factory,
        clock=clock,
        reset_port=reset_port,
        demo_mode=settings.demo_mode,
        is_prod=settings.is_prod,
    ).execute(
        actor_user_id=current.profile.user_id,
        request_id=request.state.request_id,
    )
    response = RedirectResponse("/auth/login?flash=demo_reset", status_code=303)
    response.delete_cookie("sl_session", path="/")
    return response


@router.post("/demo/toggle-user/{user_id}")
def demo_toggle_user(
    request: Request,
    user_id: UUID,
    current: RequiredDep,
    clock: ClockDep,
    uow: UowDep,
    active: Annotated[str, Form()] = "",
    reason: Annotated[str, Form()] = "",
    csrf: Annotated[str, Form(alias="_csrf")] = "",
    idempotency_key: Annotated[str, Form(alias="_idempotency_key")] = "",
) -> Response:
    _require_demo_mode(request)
    if not _csrf_ok(request, current, csrf):
        raise AuthenticationFailed("csrf_failed", status=403)
    _idempotency(idempotency_key, request)
    settings = request.app.state.settings
    ToggleDemoUser(
        uow,
        clock=clock,
        demo_mode=settings.demo_mode,
        is_prod=settings.is_prod,
    ).execute(
        actor_user_id=current.profile.user_id,
        user_id=user_id,
        active=active == "true",
        reason=reason,
        request_id=request.state.request_id,
        idempotency_key=idempotency_key,
        request_hash=canonical_request_hash(
            "POST",
            f"/demo/toggle-user/{user_id}",
            {"active": active == "true", "reason": reason},
        ),
        path=f"/demo/toggle-user/{user_id}",
    )
    return RedirectResponse(
        "/demo/ledger?flash=user_toggled",
        status_code=303,
        headers={"HX-Trigger": '{"demo:changed":{}}'},
    )
