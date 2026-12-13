"""Agent tool gateway route (SPEC/12, SPEC/04 `/agent/tools/{tool}`)."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from staffloop.application.agent_tools.confirm_tokens import ConfirmTokenService
from staffloop.application.agent_tools.contracts import ToolRegistry
from staffloop.application.agent_tools.gateway import InvokeAgentTool, ToolEnvelope
from staffloop.application.identity.agent_tokens import AgentPrincipal, AuthenticateAgentToken
from staffloop.application.ports.identity import (
    AuthenticationFailed,
    UnitOfWorkFactory,
)
from staffloop.interfaces.api.deps import get_clock, get_uow_factory
from staffloop.interfaces.api.tracing import CORRELATION_HEADER, request_correlation_id

router = APIRouter(prefix="/api/v1", tags=["agent"])

IDEMPOTENCY_HEADER = "Idempotency-Key"


class AgentToolRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    arguments: dict[str, Any] = Field(default_factory=dict)
    dry_run: bool = False
    confirm_token: str | None = Field(default=None, max_length=512)
    preview_hash: str | None = Field(
        default=None, pattern=r"^sha256:[a-f0-9]{64}$"
    )


def get_agent_principal(
    request: Request,
    clock: Annotated[Any, Depends(get_clock)],
    uow_factory: Annotated[UnitOfWorkFactory, Depends(get_uow_factory)],
) -> AgentPrincipal:
    header = request.headers.get("Authorization", "")
    scheme, _, raw = header.partition(" ")
    if scheme.lower() != "bearer" or not raw:
        raise AuthenticationFailed("authentication_required")
    use_case = AuthenticateAgentToken(uow_factory, clock=clock)
    return use_case.execute(
        raw_token=raw.strip(), request_id=request.state.request_id
    )


CurrentAgent = Annotated[AgentPrincipal, Depends(get_agent_principal)]


@router.post("/agent/tools/{tool}")
def agent_tools_invoke(
    tool: str,
    payload: AgentToolRequest,
    request: Request,
    principal: CurrentAgent,
    clock: Annotated[Any, Depends(get_clock)],
    uow_factory: Annotated[UnitOfWorkFactory, Depends(get_uow_factory)],
) -> JSONResponse:
    registry: ToolRegistry = request.app.state.agent_tools
    confirm_tokens: ConfirmTokenService = request.app.state.confirm_tokens
    correlation_id = request_correlation_id(request)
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
        headers={CORRELATION_HEADER: str(correlation_id)},
    )
