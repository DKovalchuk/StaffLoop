"""FastAPI application factory and composition root."""

from __future__ import annotations

from datetime import date, datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from fastapi import FastAPI, Request
from fastapi.staticfiles import StaticFiles
from sqlalchemy import Engine
from sqlalchemy.orm import sessionmaker

from staffloop.application.agent_tools.availability import (
    CheckAvailabilityTool,
    SuggestAlternativesTool,
)
from staffloop.application.agent_tools.confirm_tokens import ConfirmTokenService
from staffloop.application.agent_tools.contracts import ToolRegistry
from staffloop.application.agent_tools.export_payroll import ExportPayrollTool
from staffloop.application.agent_tools.export_tokens import ExportTokenService
from staffloop.application.agent_tools.get_balance import GetBalanceTool
from staffloop.application.agent_tools.hiring_tools import (
    AcceptOfferTool,
    MakeOfferTool,
    ScheduleInterviewTool,
    SubmitScorecardTool,
)
from staffloop.application.agent_tools.leave_tools import (
    DecideRequestTool,
    ProposeLeaveTool,
    ReportSickTool,
)
from staffloop.application.agent_tools.list_requests import ListRequestsTool
from staffloop.application.agent_tools.offboarding_tools import (
    CompleteTaskTool,
    GetOffboardingStatusTool,
    InitiateResignationTool,
)
from staffloop.application.documents.dossier import BuildDossier
from staffloop.application.documents.exports import BuildPayrollExport
from staffloop.application.documents.generation import GenerateDocument
from staffloop.application.documents.hiring import GenerateHiringDocument
from staffloop.bootstrap.logging import (
    configure_logging,
    install_request_logging,
    log_startup,
)
from staffloop.bootstrap.seed import demo_reset
from staffloop.bootstrap.settings import Settings, get_settings
from staffloop.core.clock import SystemClock
from staffloop.i18n.catalog import CatalogSet
from staffloop.infrastructure.availability.calendars import load_holiday_calendar
from staffloop.infrastructure.clock.virtual import DemoClock, VirtualClock
from staffloop.infrastructure.db import build_engine
from staffloop.infrastructure.db.uow import SqlUnitOfWorkFactory
from staffloop.infrastructure.documents.docx import DocxTemplateRenderer
from staffloop.infrastructure.documents.storage import LocalDocumentStorage
from staffloop.infrastructure.documents.templates import FileTemplateSource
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
    documents,
    hiring,
    offboarding,
    requests,
)
from staffloop.interfaces.api.errors import install_error_handlers
from staffloop.interfaces.api.health import router as health_router
from staffloop.interfaces.api.tracing import install_tracing
from staffloop.interfaces.web.calendar_pages import router as calendar_pages_router
from staffloop.interfaces.web.demo_pages import router as demo_pages_router
from staffloop.interfaces.web.document_pages import router as document_pages_router
from staffloop.interfaces.web.hiring_pages import router as hiring_pages_router
from staffloop.interfaces.web.manager_pages import router as manager_pages_router
from staffloop.interfaces.web.offboarding_pages import router as offboarding_pages_router
from staffloop.interfaces.web.pages import router as web_router
from staffloop.interfaces.web.preferences_pages import router as preferences_router
from staffloop.interfaces.web.render import STATIC_DIR
from staffloop.interfaces.web.request_pages import router as request_pages_router
from staffloop.interfaces.web.trace_pages import router as trace_pages_router
from staffloop.interfaces.web.workspace_pages import router as workspace_router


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


class _DemoResetAdapter:
    """Bootstrap adapter for the application-level demo reset port."""

    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def reset(self) -> dict[str, object]:
        return demo_reset(self._engine, allowed=True).as_dict()


def create_app(settings: Settings | None = None) -> FastAPI:
    """Build the application. Uvicorn uses this as a factory."""
    resolved = settings or get_settings()
    app = FastAPI(title=resolved.app_name, version=resolved.app_version)
    engine = build_engine(resolved.database_url) if resolved.database_url else None
    app.state.settings = resolved
    app.state.engine = engine
    app.state.uow_factory = SqlUnitOfWorkFactory(engine) if engine is not None else None
    system_clock = SystemClock(ZoneInfo(resolved.business_timezone))
    app.state.real_clock = system_clock
    app.state.clock = (
        DemoClock(VirtualClock(sessionmaker(engine)), system_clock)
        if engine is not None and resolved.demo_mode
        else system_clock
    )
    configure_logging(resolved, lambda: app.state.clock)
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
    app.state.offer_accept_limiter = ToolRateLimiter()
    if app.state.uow_factory is not None:
        app.state.export_tokens = ExportTokenService(app.state.uow_factory, clock=tool_clock)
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
        app.state.agent_tools.register(
            InitiateResignationTool(
                app.state.uow_factory,
                clock=tool_clock,
                calendars=load_holiday_calendar,
            )
        )
        app.state.agent_tools.register(CompleteTaskTool(app.state.uow_factory, clock=tool_clock))
        app.state.agent_tools.register(
            GetOffboardingStatusTool(app.state.uow_factory, clock=tool_clock)
        )
        app.state.agent_tools.register(
            ExportPayrollTool(
                app.state.uow_factory,
                clock=tool_clock,
                tokens=app.state.export_tokens,
                calendars=load_holiday_calendar,
            )
        )
        app.state.confirm_tokens = ConfirmTokenService(app.state.uow_factory, clock=tool_clock)
    else:
        app.state.confirm_tokens = None
        app.state.export_tokens = None
    app.state.document_storage = LocalDocumentStorage(Path(resolved.documents_root))
    app.state.document_templates = FileTemplateSource(Path(resolved.templates_root))
    app.state.document_generation = (
        GenerateDocument(
            app.state.uow_factory,
            renderer=DocxTemplateRenderer(),
            storage=app.state.document_storage,
            templates=app.state.document_templates,
            clock=app.state.clock,
        )
        if app.state.uow_factory is not None
        else None
    )
    app.state.build_dossier = (
        BuildDossier(
            app.state.uow_factory,
            storage=app.state.document_storage,
            clock=app.state.clock,
        )
        if app.state.uow_factory is not None
        else None
    )
    app.state.build_payroll_export = (
        BuildPayrollExport(app.state.uow_factory, clock=app.state.clock)
        if app.state.uow_factory is not None
        else None
    )
    app.state.hiring_documents = (
        GenerateHiringDocument(app.state.uow_factory, generator=app.state.document_generation)
        if app.state.document_generation is not None
        else None
    )
    if app.state.uow_factory is not None and app.state.hiring_documents is not None:
        app.state.agent_tools.register(
            MakeOfferTool(
                app.state.uow_factory,
                clock=tool_clock,
                calendars=load_holiday_calendar,
                documents=app.state.hiring_documents,
            )
        )
    app.state.catalogs = CatalogSet.load()
    if app.state.uow_factory is not None and app.state.hiring_documents is not None:
        app.state.agent_tools.register(
            AcceptOfferTool(
                app.state.uow_factory,
                clock=tool_clock,
                calendars=load_holiday_calendar,
                documents=app.state.hiring_documents,
                catalogs=app.state.catalogs,
            )
        )
    if engine is not None:
        app.state.demo_reset = _DemoResetAdapter(engine)
    else:
        app.state.demo_reset = None
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")
    app.include_router(health_router)
    app.include_router(auth.router)
    app.include_router(admin.router)
    app.include_router(agent_tokens.router)
    app.include_router(documents.router)
    app.include_router(hiring.router)
    app.include_router(requests.router)
    app.include_router(agent_tools_api.router)
    app.include_router(assist.router)
    app.include_router(offboarding.router)
    app.include_router(web_router)
    app.include_router(preferences_router)
    app.include_router(workspace_router)
    app.include_router(request_pages_router)
    app.include_router(offboarding_pages_router)
    app.include_router(hiring_pages_router)
    app.include_router(document_pages_router)
    app.include_router(calendar_pages_router)
    app.include_router(manager_pages_router)
    app.include_router(demo_pages_router)
    app.include_router(trace_pages_router)
    install_error_handlers(app)
    install_request_logging(app)
    install_tracing(app)

    @app.middleware("http")
    async def security_headers(request: Request, call_next):  # type: ignore[no-untyped-def]
        response = await call_next(request)
        response.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; img-src 'self' data:; style-src 'self'; "
            "script-src 'self'; form-action 'self'; frame-ancestors 'none'; base-uri 'self'",
        )
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        response.headers.setdefault("X-Frame-Options", "DENY")
        if request.url.path in {"/healthz", "/readyz", "/version"}:
            response.headers.setdefault("Access-Control-Allow-Origin", "*")
            response.headers.setdefault("Cache-Control", "no-store")
        return response

    log_startup(app)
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
