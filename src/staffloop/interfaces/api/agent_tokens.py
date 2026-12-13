"""Admin API for scoped agent tokens (SPEC/04, SPEC/13 §10.1, T11a)."""

from __future__ import annotations

from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import JSONResponse

from staffloop.application.administration.manage_access import AdminMutation
from staffloop.application.identity.agent_tokens import (
    AgentTokenView,
    IssueAgentToken,
    ListAgentTokens,
    RevokeAgentToken,
)
from staffloop.application.ports.identity import UnitOfWorkFactory
from staffloop.interfaces.api.agent_token_schemas import (
    AgentTokenIssueRequest,
    AgentTokenIssueResponse,
    AgentTokenList,
    AgentTokenRevokeRequest,
    AgentTokenViewSchema,
)
from staffloop.interfaces.api.deps import (
    CsrfProtected,
    CurrentSession,
    IdempotencyKey,
    canonical_request_hash,
    get_clock,
    get_uow_factory,
)

router = APIRouter(prefix="/api/v1", tags=["admin"])


def _view_schema(view: AgentTokenView) -> AgentTokenViewSchema:
    return AgentTokenViewSchema(
        id=view.id,
        user_id=view.user_id,
        name=view.name,
        token_prefix=view.token_prefix,
        scopes=list(view.scopes),
        status=view.status,
        expires_at=view.expires_at,
        created_at=view.created_at,
        last_used_at=view.last_used_at,
        revoked_at=view.revoked_at,
        version=view.version,
    )


def _mutation_response(result: AdminMutation) -> JSONResponse:
    headers = {"Idempotency-Replayed": "true"} if result.replayed else None
    return JSONResponse(content=result.body, status_code=result.status_code, headers=headers)


@router.get("/admin/agent-tokens", response_model=AgentTokenList)
def admin_agent_tokens_list(
    request: Request,
    current: CurrentSession,
    clock: Annotated[Any, Depends(get_clock)],
    uow_factory: Annotated[UnitOfWorkFactory, Depends(get_uow_factory)],
    user_id: Annotated[UUID | None, Query()] = None,
    status: Annotated[Literal["active", "revoked", "expired", "all"] | None, Query()] = "active",
) -> AgentTokenList:
    tokens = ListAgentTokens(uow_factory, clock=clock).execute(
        actor_user_id=current.profile.user_id,
        user_id=user_id,
        status=None if status == "all" else status,
        request_id=request.state.request_id,
    )
    return AgentTokenList(items=[_view_schema(token) for token in tokens])


@router.post("/admin/agent-tokens", response_model=AgentTokenIssueResponse, status_code=201)
def admin_agent_tokens_issue(
    payload: AgentTokenIssueRequest,
    request: Request,
    current: CurrentSession,
    csrf: CsrfProtected,
    clock: Annotated[Any, Depends(get_clock)],
    uow_factory: Annotated[UnitOfWorkFactory, Depends(get_uow_factory)],
) -> AgentTokenIssueResponse:
    result = IssueAgentToken(uow_factory, clock=clock).execute(
        actor_user_id=current.profile.user_id,
        user_id=payload.user_id,
        name=payload.name,
        scopes=frozenset(payload.scopes),
        ttl_hours=payload.ttl_hours,
        request_id=request.state.request_id,
    )
    return AgentTokenIssueResponse(token=result.raw, token_view=_view_schema(result.view))


@router.post("/admin/agent-tokens/{token_id}/revoke", response_model=AgentTokenViewSchema)
def admin_agent_tokens_revoke(
    token_id: UUID,
    payload: AgentTokenRevokeRequest,
    request: Request,
    current: CurrentSession,
    csrf: CsrfProtected,
    idempotency_key: IdempotencyKey,
    clock: Annotated[Any, Depends(get_clock)],
    uow_factory: Annotated[UnitOfWorkFactory, Depends(get_uow_factory)],
) -> JSONResponse:
    result = RevokeAgentToken(uow_factory, clock=clock).execute(
        actor_user_id=current.profile.user_id,
        token_id=token_id,
        expected_version=payload.expected_version,
        reason=payload.reason,
        idempotency_key=idempotency_key,
        request_hash=canonical_request_hash(
            "POST", request.url.path, payload.model_dump(mode="json")
        ),
        method="POST",
        path=request.url.path,
        request_id=request.state.request_id,
    )
    return _mutation_response(result)
