"""HTML routes for the shell, sign-in and cabinet (T07a; SPEC/05_UI.md P01/P02)."""

from __future__ import annotations

import hmac
from datetime import datetime, timedelta
from typing import Annotated, Any
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response

from staffloop.application.absences.cabinet import ReadCabinet
from staffloop.application.administration.demo import ListDemoPersonas
from staffloop.application.identity.authenticate import (
    AuthenticateSession,
    DemoLogin,
    Logout,
    PasswordLogin,
    SessionContext,
)
from staffloop.application.ports.identity import (
    ApplicationError,
    AuthenticationFailed,
    RateLimited,
    SessionTokenCodec,
    UnitOfWorkFactory,
)
from staffloop.core.clock import Clock
from staffloop.interfaces.api.deps import (
    SESSION_COOKIE,
    client_ip,
    get_clock,
    get_identity_provider,
    get_policies,
    get_tokens,
    get_uow_factory,
    user_agent,
)
from staffloop.interfaces.web.layout import render_login, render_page
from staffloop.interfaces.web.mock_data import (
    GOALS,
    SCHEDULE,
    manager_of,
    person_for_profile,
    team_for,
    upcoming_events,
)
from staffloop.interfaces.web.render import UiContext, render, resolve_ui

router = APIRouter(tags=["web"], include_in_schema=False)

ClockDep = Annotated[Any, Depends(get_clock)]
TokensDep = Annotated[SessionTokenCodec, Depends(get_tokens)]
UowDep = Annotated[UnitOfWorkFactory, Depends(get_uow_factory)]
PoliciesDep = Annotated[Any, Depends(get_policies)]
ProviderDep = Annotated[Any, Depends(get_identity_provider)]


def _session_now(request: Request, clock: Clock) -> datetime:
    """Session lifetime follows real time in demo mode; business time is virtual."""
    if request.app.state.settings.demo_mode:
        return request.app.state.real_clock.now()
    return clock.now()


def optional_session(
    request: Request,
    clock: ClockDep,
    tokens: TokensDep,
    uow_factory: UowDep,
) -> SessionContext | None:
    """Resolve the session cookie when present; anonymous pages must not fail."""
    try:
        current = AuthenticateSession(
            uow_factory,
            tokens=tokens,
            demo_mode=bool(request.app.state.settings.demo_mode),
        ).execute(
            cookie_value=request.cookies.get(SESSION_COOKIE),
            now=_session_now(request, clock),
            request_id=request.state.request_id,
            profile_now=clock.now() if request.app.state.settings.demo_mode else None,
        )
    except AuthenticationFailed as exc:
        if exc.code == "user_disabled":
            raise
        return None
    request.state.current_session = current
    return current


CurrentDep = Annotated[SessionContext, Depends(optional_session)]


def require_current(current: CurrentDep, request: Request) -> SessionContext:
    if current is None:
        raise AuthenticationFailed("authentication_required")
    request.state.current_session = current
    return current


RequiredDep = Annotated[SessionContext, Depends(require_current)]


def _ui(request: Request, current: SessionContext | None = None) -> UiContext:
    return resolve_ui(
        request,
        preferred_locale=current.profile.preferred_locale if current is not None else None,
    )


def _safe_next(raw: str | None) -> str:
    if not raw:
        return "/me"
    if len(raw) > 2000 or not raw.startswith("/") or raw.startswith("//") or "\\" in raw:
        return "/me"
    parsed = urlsplit(raw)
    if parsed.scheme or parsed.netloc:
        return "/me"
    return raw


def _set_session_cookie(response: Response, request: Request, result: Any, now: Any) -> None:
    max_age = max(1, int((result.session.absolute_expires_at - now).total_seconds()))
    response.set_cookie(
        SESSION_COOKIE,
        result.cookie_value,
        max_age=max_age,
        httponly=True,
        samesite="lax",
        secure=request.url.scheme == "https",
        path="/",
    )


def _login_redirect(request: Request, location: str) -> Response:
    if request.headers.get("HX-Request") == "true":
        return Response(status_code=204, headers={"HX-Redirect": location})
    return RedirectResponse(location, status_code=303)


def _personas(request: Request, ui: UiContext) -> list[dict[str, Any]]:
    if not request.app.state.settings.demo_mode:
        return []
    try:
        settings = request.app.state.settings
        roster = ListDemoPersonas(
            request.app.state.uow_factory,
            clock=request.app.state.clock,
            demo_mode=settings.demo_mode,
            is_prod=settings.is_prod,
        ).execute(actor_user_id=None)
    except Exception:
        return []
    return [
        {
            "user_id": str(persona.user_id),
            "display_name": persona.display_name,
            "email": persona.email,
            "role_code": persona.role_code,
            "role_label": (
                ui.translator.t(f"role.{persona.role_code}")
                if persona.role_code and ui.translator.has(f"role.{persona.role_code}")
                else persona.role_code or ""
            ),
            "active": persona.active,
        }
        for persona in roster
    ]


@router.get("/", name="root")
def root(current: CurrentDep) -> Response:
    if current is None:
        return RedirectResponse("/auth/login?next=/me", status_code=303)
    return RedirectResponse("/me", status_code=303)


@router.get("/auth/login", name="login", response_class=HTMLResponse)
def login_page(
    request: Request,
    current: CurrentDep,
    next: str | None = None,
) -> Response:
    if current is not None:
        return RedirectResponse(_safe_next(next), status_code=303)
    ui = _ui(request)
    return render_login(
        request,
        ui,
        personas=_personas(request, ui),
        next_url=_safe_next(next),
        error_code="session_expired" if request.query_params.get("expired") == "1" else None,
    )


@router.post("/auth/login")
def login_submit(
    request: Request,
    clock: ClockDep,
    tokens: TokensDep,
    uow_factory: UowDep,
    provider: ProviderDep,
    mode: Annotated[str, Form()] = "password",
    email: Annotated[str, Form()] = "",
    password: Annotated[str, Form()] = "",
    user_id: Annotated[str, Form()] = "",
    next: Annotated[str, Form()] = "/me",
) -> Response:
    ui = _ui(request)
    target = _safe_next(next)
    now = _session_now(request, clock)
    previous = request.cookies.get(SESSION_COOKIE)
    try:
        if mode == "demo":
            result = DemoLogin(
                uow_factory,
                tokens=tokens,
                demo_mode=bool(request.app.state.settings.demo_mode),
                # The virtual clock may jump by up to 30 days in one click; the
                # operator session must survive the demo time travel.
                idle_ttl=timedelta(days=365),
                absolute_ttl=timedelta(days=365),
            ).execute(
                user_id=_uuid_or_fail(user_id),
                now=now,
                profile_now=clock.now() if request.app.state.settings.demo_mode else None,
                ip_address=client_ip(request),
                user_agent=user_agent(request),
                previous_cookie=previous,
                request_id=request.state.request_id,
            )
        else:
            account = email.strip().lower()
            limiter = request.app.state.login_limiter
            retry_after = limiter.retry_after(ip=client_ip(request), account=account, now=now)
            if retry_after is not None:
                raise RateLimited(retry_after)
            limiter.record(ip=client_ip(request), account=account, now=now)
            result = PasswordLogin(
                uow_factory,
                provider=provider,
                tokens=tokens,
                idle_ttl=timedelta(days=365)
                if request.app.state.settings.demo_mode
                else timedelta(minutes=30),
                absolute_ttl=timedelta(days=365)
                if request.app.state.settings.demo_mode
                else timedelta(hours=8),
            ).execute(
                email=email,
                password=password,
                now=now,
                ip_address=client_ip(request),
                user_agent=user_agent(request),
                previous_cookie=previous,
                request_id=request.state.request_id,
            )
    except AuthenticationFailed as exc:
        status = int(getattr(exc, "status", 401))
        error_code = exc.code
        if error_code == "invalid_credentials":
            status = 401
        return render_login(
            request,
            ui,
            personas=_personas(request, ui),
            next_url=target,
            error_code=error_code,
            email=email,
            status_code=status,
        )
    except RateLimited as exc:
        response = render_login(
            request,
            ui,
            personas=_personas(request, ui),
            next_url=target,
            error_message=ui.translator.t("auth.rate_limited", seconds=exc.retry_after),
            email=email,
            status_code=429,
        )
        response.headers["Retry-After"] = str(exc.retry_after)
        response.headers["RateLimit-Remaining"] = "0"
        return response
    response = _login_redirect(request, target)
    _set_session_cookie(response, request, result, now)
    return response


def _uuid_or_fail(raw: str) -> Any:
    from uuid import UUID

    try:
        return UUID(raw)
    except (ValueError, TypeError) as exc:
        raise AuthenticationFailed("invalid_credentials") from exc


@router.post("/auth/logout")
def logout_submit(
    request: Request,
    current: CurrentDep,
    clock: ClockDep,
    tokens: TokensDep,
    uow_factory: UowDep,
    csrf: Annotated[str, Form(alias="_csrf")] = "",
) -> Response:
    if current is not None:
        tokens_codec: SessionTokenCodec = request.app.state.tokens
        if not csrf or not hmac.compare_digest(
            tokens_codec.token_hash(csrf), current.session.csrf_hash
        ):
            raise AuthenticationFailed("csrf_failed", status=403)
    Logout(uow_factory, tokens=tokens).execute(
        cookie_value=request.cookies.get(SESSION_COOKIE),
        now=_session_now(request, clock),
        request_id=request.state.request_id,
    )
    response: Response
    if request.headers.get("HX-Request") == "true":
        response = Response(
            status_code=204, headers={"HX-Redirect": "/auth/login?flash=signed_out"}
        )
    else:
        response = RedirectResponse("/auth/login?flash=signed_out", status_code=303)
    response.delete_cookie(SESSION_COOKIE, path="/")
    return response


@router.get("/me", name="cabinet", response_class=HTMLResponse)
def cabinet_page(
    request: Request,
    current: RequiredDep,
    clock: ClockDep,
    uow_factory: UowDep,
    policies: PoliciesDep,
) -> Response:
    ui = _ui(request, current)
    fragment = request.query_params.get("fragment")
    if fragment is not None and fragment not in _CABINET_FRAGMENTS:
        raise ApplicationError("unknown_fragment", status=422)
    view = ReadCabinet(
        uow_factory,  # type: ignore[arg-type]
        clock=clock,
        policies=policies,
    ).execute(
        actor_user_id=current.profile.user_id,
        request_id=request.state.request_id,
    )
    mock_person = person_for_profile(current.profile)
    page_context: dict[str, object] = {
        "cabinet": view,
        "today": clock.now().date(),
        "mock_person": mock_person,
        "manager": manager_of(mock_person),
        "team": team_for(mock_person),
        "events": upcoming_events(),
        "schedule": SCHEDULE,
        "goals": GOALS,
    }
    if fragment is not None:
        return render(
            request,
            _CABINET_FRAGMENTS[fragment],
            _page_context(request, ui, current, page_context),
        )
    if request.headers.get("HX-Request") == "true":
        return render(
            request,
            "partials/workspace/overview.html",
            _page_context(request, ui, current, page_context),
        )
    return render_page(
        request,
        ui,
        "pages/cabinet.html",
        current=current,
        active="/me",
        context=page_context,
    )


_CABINET_FRAGMENTS = {
    "cabinet.balance": "partials/cabinet/balance.html",
    "cabinet.upcoming": "partials/cabinet/upcoming.html",
    "cabinet.requests": "partials/cabinet/requests.html",
    "cabinet.quick-actions": "partials/cabinet/quick_actions.html",
}


def _page_context(
    request: Request,
    ui: UiContext,
    current: SessionContext,
    page: dict[str, object],
) -> dict[str, object]:
    from staffloop.interfaces.web.layout import shell_context

    return shell_context(request, ui, current=current, active="/me", **page)
