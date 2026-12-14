"""Agent tool gateway route (SPEC/12, SPEC/04 `/agent/tools/{tool}`)."""

from __future__ import annotations

import hashlib
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from staffloop.application.agent_tools.confirm_tokens import ConfirmTokenService
from staffloop.application.agent_tools.contracts import ToolPrincipal, ToolRegistry
from staffloop.application.agent_tools.gateway import InvokeAgentTool, ToolEnvelope
from staffloop.application.identity.agent_tokens import AuthenticateAgentToken
from staffloop.application.ports.identity import (
    ApplicationError,
    AuthenticationFailed,
    UnitOfWorkFactory,
)
from staffloop.domain.identity_access.agent_token import AGENT_TOKEN_PREFIX
from staffloop.interfaces.api.deps import get_clock, get_uow_factory
from staffloop.interfaces.api.tracing import correlation_id_of

router = APIRouter(prefix="/api/v1", tags=["agent"])

IDEMPOTENCY_HEADER = "Idempotency-Key"


class AgentToolRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    arguments: dict[str, Any] = Field(default_factory=dict)
    dry_run: bool = False
    confirm_token: str | None = Field(default=None, max_length=512)
    preview_hash: str | None = Field(default=None, pattern=r"^sha256:[a-f0-9]{64}$")


def _bearer(request: Request) -> str:
    header = request.headers.get("Authorization", "")
    scheme, _, raw = header.partition(" ")
    if scheme.lower() != "bearer" or not raw.strip():
        raise AuthenticationFailed("authentication_required")
    return raw.strip()


def _agent_principal(
    request: Request,
    clock: Any,
    uow_factory: UnitOfWorkFactory,
) -> ToolPrincipal:
    use_case = AuthenticateAgentToken(uow_factory, clock=clock)
    principal = use_case.execute(raw_token=_bearer(request), request_id=request.state.request_id)
    request.state.actor_id = str(principal.token.id)
    return ToolPrincipal.from_agent(principal)


def _offer_principal(request: Request, uow_factory: UnitOfWorkFactory) -> ToolPrincipal:
    raw = _bearer(request)
    if raw.startswith(AGENT_TOKEN_PREFIX):
        raise ApplicationError("scope_insufficient", status=403)
    offer_token_hash = hashlib.sha256(raw.encode("utf-8")).hexdigest()
    with uow_factory() as uow:
        offer = uow.offers.get_by_token_hash(offer_token_hash)
    if offer is None:
        raise ApplicationError("offer_token_invalid", status=401)
    request.state.actor_id = str(offer.id)
    return ToolPrincipal.from_offer(
        organization_id=offer.organization_id,
        offer_id=offer.id,
        offer_token_hash=offer_token_hash,
        candidate_id=offer.candidate_id,
    )


def _principal_for(
    request: Request,
    tool: Any,
    clock: Any,
    uow_factory: UnitOfWorkFactory,
) -> ToolPrincipal:
    if getattr(tool, "principal_binding", "agent") == "offer_token":
        return _offer_principal(request, uow_factory)
    return _agent_principal(request, clock, uow_factory)


@router.post("/agent/tools/{tool}")
def agent_tools_invoke(
    tool: str,
    payload: AgentToolRequest,
    request: Request,
    clock: Annotated[Any, Depends(get_clock)],
    uow_factory: Annotated[UnitOfWorkFactory, Depends(get_uow_factory)],
) -> JSONResponse:
    registry: ToolRegistry = request.app.state.agent_tools
    resolved = registry.get(tool)
    if resolved is None:
        raise ApplicationError("not_found", status=404)
    principal = _principal_for(request, resolved, clock, uow_factory)
    confirm_tokens: ConfirmTokenService = request.app.state.confirm_tokens
    correlation_id = correlation_id_of(request)
    gateway = InvokeAgentTool(
        uow_factory,
        clock=clock,
        registry=registry,
        confirm_tokens=confirm_tokens,
        limiter=request.app.state.tool_limiter,
    )
    idempotency_key = request.headers.get(IDEMPOTENCY_HEADER)
    if payload.dry_run:
        idempotency_key = None
    envelope = ToolEnvelope(
        arguments=payload.arguments,
        dry_run=payload.dry_run,
        confirm_token=payload.confirm_token,
        preview_hash=payload.preview_hash,
    )
    response = gateway.execute(
        principal=principal,
        tool_name=tool,
        envelope=envelope,
        request_id=request.state.request_id,
        correlation_id=correlation_id,
        idempotency_key=idempotency_key,
    )
    return JSONResponse(
        content=response.body,
        status_code=response.status_code,
    )
