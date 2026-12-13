"""FastAPI application factory and composition root."""

from __future__ import annotations

import re
from datetime import date, datetime
from typing import Any
from uuid import uuid4
from zoneinfo import ZoneInfo

from fastapi import FastAPI, Request

from staffloop.application.agent_tools.availability import (
    CheckAvailabilityTool,
    SuggestAlternativesTool,
)
from staffloop.application.agent_tools.confirm_tokens import ConfirmTokenService
from staffloop.application.agent_tools.contracts import ToolRegistry
from staffloop.application.agent_tools.get_balance import GetBalanceTool
from staffloop.application.agent_tools.hiring_tools import (
    ScheduleInterviewTool,
    SubmitScorecardTool,
)
from staffloop.application.agent_tools.leave_tools import (
    DecideRequestTool,
    ProposeLeaveTool,
    ReportSickTool,
)
from staffloop.application.agent_tools.list_requests import ListRequestsTool
from staffloop.bootstrap.settings import Settings, get_settings
from staffloop.core.clock import SystemClock
from staffloop.infrastructure.availability.calendars import load_holiday_calendar
from staffloop.infrastructure.db import build_engine
from staffloop.infrastructure.db.uow import SqlUnitOfWorkFactory
from staffloop.infrastructure.llm.offline import OfflineLlm
from staffloop.infrastructure.llm.openai import OpenAiCompatibleLlm
from staffloop.infrastructure.llm.resilience import ResilientLlm
from staffloop.infrastructure.policy.catalogue import FilePolicyCatalogue
from staffloop.infrastructure.security.passwords import Argon2idPasswordHasher
from staffloop.infrastructure.security.providers import LocalPasswordIdentityProvider
from staffloop.infrastructure.security.rate_limit import LoginRateLimiter, ToolRateLimiter
from staffloop.infrastructure.security.sessions import SignedSessionTokenCodec
from staffloop.interfaces.api import (
    admin,
    agent_tokens,
    agent_tools_api,
    assist,
    auth,
    hiring,
    offboarding,
    requests,
)
from staffloop.interfaces.api.errors import install_error_handlers
from staffloop.interfaces.api.health import router as health_router

_REQUEST_ID = re.compile(r"^[A-Za-z0-9._:-]{8,128}$")


class _AppClock:
    """Clock facade that reads the current ``app.state.clock`` at call time.

    Tests and the demo panel replace ``app.state.clock`` after the app factory has built the
    use cases; a captured SystemClock would otherwise keep the wall clock and break the
    virtual-clock contract for the agent tools.
    """

    def __init__(self, app: FastAPI) -> None:
        self._app = app

    def now(self) -> datetime:
        return self._app.state.clock.now()

    def today(self) -> date:
        return self._app.state.clock.today()


def create_app(settings: Settings | None = None) -> FastAPI:
    """Build the application. Uvicorn uses this as a factory."""
    resolved = settings or get_settings()
    app = FastAPI(title=resolved.app_name, version=resolved.app_version)
    engine = build_engine(resolved.database_url) if resolved.database_url else None
    app.state.settings = resolved
    app.state.engine = engine
    app.state.uow_factory = SqlUnitOfWorkFactory(engine) if engine is not None else None
    app.state.clock = SystemClock(ZoneInfo(resolved.business_timezone))
    tool_clock = _AppClock(app)
    app.state.tokens = SignedSessionTokenCodec(resolved.secret_key)
    hasher = Argon2idPasswordHasher()
    app.state.hasher = hasher
    app.state.identity_providers = {"local": LocalPasswordIdentityProvider(hasher)}
    app.state.login_limiter = LoginRateLimiter()
    app.state.policies = FilePolicyCatalogue()
    app.state.ai_limiter = ToolRateLimiter()
    app.state.llm = _build_llm(resolved)
    app.state.agent_tools = ToolRegistry()
    app.state.tool_limiter = ToolRateLimiter()
    if app.state.uow_factory is not None:
        app.state.agent_tools.register(ListRequestsTool(app.state.uow_factory, clock=tool_clock))
        app.state.agent_tools.register(GetBalanceTool(app.state.uow_factory, clock=tool_clock))
        app.state.agent_tools.register(
            CheckAvailabilityTool(
                app.state.uow_factory,
                clock=tool_clock,
                policies=app.state.policies,
            )
        )
        app.state.agent_tools.register(
            SuggestAlternativesTool(
                app.state.uow_factory,
                clock=tool_clock,
                policies=app.state.policies,
            )
        )
        for tool_class in (ProposeLeaveTool, ReportSickTool, DecideRequestTool):
            app.state.agent_tools.register(
                tool_class(
                    app.state.uow_factory,
                    clock=tool_clock,
                    policies=app.state.policies,
                )
            )
        for hiring_tool in (ScheduleInterviewTool, SubmitScorecardTool):
            app.state.agent_tools.register(
                hiring_tool(
                    app.state.uow_factory,
                    clock=tool_clock,
                    calendars=load_holiday_calendar,
                )
            )
        app.state.confirm_tokens = ConfirmTokenService(app.state.uow_factory, clock=tool_clock)
    else:
        app.state.confirm_tokens = None
    app.include_router(health_router)
    app.include_router(auth.router)
    app.include_router(admin.router)
    app.include_router(agent_tokens.router)
    app.include_router(hiring.router)
    app.include_router(requests.router)
    app.include_router(agent_tools_api.router)
    app.include_router(assist.router)
    app.include_router(offboarding.router)
    install_error_handlers(app)

    @app.middleware("http")
    async def request_id_middleware(request: Request, call_next):  # type: ignore[no-untyped-def]
        supplied = request.headers.get("X-Request-ID")
        request.state.request_id = (
            supplied if supplied and _REQUEST_ID.match(supplied) else uuid4().hex
        )
        response = await call_next(request)
        response.headers["X-Request-ID"] = request.state.request_id
        return response

    @app.get("/", tags=["web"])
    def root() -> dict[str, str]:
        return {
            "name": resolved.app_name,
            "version": resolved.app_version,
            "status": "scaffold",
        }

    return app


def _build_llm(settings: Settings) -> Any:
    """Select the offline or the OpenAI-compatible provider at the composition root."""
    if not settings.ai_enabled:
        return OfflineLlm()
    assert settings.llm_base_url is not None
    assert settings.llm_model is not None
    assert settings.llm_api_key is not None
    adapter = OpenAiCompatibleLlm(
        base_url=settings.llm_base_url,
        api_key=settings.llm_api_key.get_secret_value(),
        model=settings.llm_model,
        timeout_seconds=settings.llm_timeout_seconds,
        offline=settings.offline,
    )
    return ResilientLlm(
        adapter,
        max_concurrency=settings.llm_max_concurrency,
        log_llm=settings.log_llm,
    )
