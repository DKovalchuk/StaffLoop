"""Session lifecycle and current-principal routes (SPEC/04_API.yaml auth/me)."""

from __future__ import annotations

from datetime import timedelta
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request, Response

from staffloop.application.identity.authenticate import (
    AuthenticateSession,
    DemoLogin,
    Logout,
    PasswordLogin,
    ReadPrincipal,
)
from staffloop.application.ports.identity import (
    AuthenticationFailed,
    RateLimited,
    SessionTokenCodec,
    UnitOfWorkFactory,
)
from staffloop.interfaces.api.deps import (
    SESSION_COOKIE,
    CurrentSession,
    client_ip,
    get_clock,
    get_identity_provider,
    get_settings,
    get_tokens,
    get_uow_factory,
    require_csrf,
    session_now,
    user_agent,
)
from staffloop.interfaces.api.schemas import (
    LoginRequest,
    LoginResponse,
    MeResponse,
    delegation_view,
    login_response,
    session_view,
    user_view,
)

router = APIRouter(prefix="/api/v1", tags=["auth"])


def _set_session_cookie(response: Response, value: str, *, secure: bool, max_age: int) -> None:
    response.set_cookie(
        SESSION_COOKIE,
        value,
        max_age=max_age,
        httponly=True,
        samesite="lax",
        secure=secure,
        path="/",
    )


@router.post("/auth/login", response_model=LoginResponse)
def auth_login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    clock: Annotated[Any, Depends(get_clock)],
    tokens: Annotated[SessionTokenCodec, Depends(get_tokens)],
    identity_provider: Annotated[Any, Depends(get_identity_provider)],
    uow_factory: Annotated[UnitOfWorkFactory, Depends(get_uow_factory)],
) -> LoginResponse:
    settings = get_settings(request)
    now = session_now(request, clock)
    previous = request.cookies.get(SESSION_COOKIE)
    if payload.mode == "password":
        account = (payload.email or "").strip().lower()
        limiter = request.app.state.login_limiter
        retry_after = limiter.retry_after(ip=client_ip(request), account=account, now=now)
        if retry_after is not None:
            raise RateLimited(retry_after)
        limiter.record(ip=client_ip(request), account=account, now=now)
    if payload.mode == "password":
        result = PasswordLogin(
            uow_factory,
            provider=identity_provider,
            tokens=tokens,
            idle_ttl=timedelta(days=365) if settings.demo_mode else timedelta(minutes=30),
            absolute_ttl=timedelta(days=365) if settings.demo_mode else timedelta(hours=8),
        ).execute(
            email=payload.email or "",
            password=payload.password or "",
            now=now,
            profile_now=clock.now() if settings.demo_mode else None,
            ip_address=client_ip(request),
            user_agent=user_agent(request),
            previous_cookie=previous,
            request_id=request.state.request_id,
        )
    else:
        result = DemoLogin(
            uow_factory,
            tokens=tokens,
            demo_mode=bool(settings.demo_mode),
            idle_ttl=timedelta(days=365) if settings.demo_mode else timedelta(minutes=30),
            absolute_ttl=timedelta(days=365) if settings.demo_mode else timedelta(hours=8),
        ).execute(
            user_id=payload.user_id,  # type: ignore[arg-type]
            now=now,
            profile_now=clock.now() if settings.demo_mode else None,
            ip_address=client_ip(request),
            user_agent=user_agent(request),
            previous_cookie=previous,
            request_id=request.state.request_id,
        )
    request.state.actor_id = str(result.profile.user_id)
    max_age = max(1, int((result.session.absolute_expires_at - now).total_seconds()))
    _set_session_cookie(
        response, result.cookie_value, secure=request.url.scheme == "https", max_age=max_age
    )
    return login_response(result)


@router.post("/auth/logout", status_code=204)
def auth_logout(
    request: Request,
    clock: Annotated[Any, Depends(get_clock)],
    tokens: Annotated[SessionTokenCodec, Depends(get_tokens)],
    uow_factory: Annotated[UnitOfWorkFactory, Depends(get_uow_factory)],
) -> Response:
    cookie = request.cookies.get(SESSION_COOKIE)
    try:
        current = AuthenticateSession(
            uow_factory, tokens=tokens, demo_mode=bool(get_settings(request).demo_mode)
        ).execute(
            cookie_value=cookie,
            now=session_now(request, clock),
            request_id=request.state.request_id,
        )
    except AuthenticationFailed:
        current = None
    if current is not None:
        request.state.actor_id = str(current.profile.user_id)
        require_csrf(request, current)
    Logout(uow_factory, tokens=tokens).execute(
        cookie_value=cookie,
        now=session_now(request, clock),
        request_id=request.state.request_id,
    )
    response = Response(status_code=204)
    response.delete_cookie(SESSION_COOKIE, path="/")
    return response


@router.get("/me", response_model=MeResponse)
def me_read(
    request: Request,
    current: CurrentSession,
    clock: Annotated[Any, Depends(get_clock)],
    uow_factory: Annotated[UnitOfWorkFactory, Depends(get_uow_factory)],
) -> MeResponse:
    detail = ReadPrincipal(uow_factory).execute(user_id=current.profile.user_id, now=clock.now())
    return MeResponse(
        user=user_view(current.profile),
        session=session_view(current.session),
        csrf_token=current.csrf_token,
        locale=current.profile.preferred_locale,
        demo_mode=current.demo_mode,
        delegations=[delegation_view(rule) for rule in detail.delegated_to],
        delegated_from=[delegation_view(rule) for rule in detail.delegated_from],
    )
