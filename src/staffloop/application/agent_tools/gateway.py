"""Agent tool gateway: envelope, two-phase, audit, scopes and rate limits.

The gateway is the only place that trusts a bearer token and the only place that writes the
tool-level audit row. Mutating tools own their transactional domain work and idempotency;
the gateway owns the single-use confirmation token and the preview re-validation.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any
from uuid import UUID, uuid4

import structlog

from staffloop.application.agent_tools.canonical import prefixed, sha256_hex
from staffloop.application.agent_tools.confirm_tokens import ConfirmTokenService
from staffloop.application.agent_tools.contracts import (
    AgentTool,
    ToolContext,
    ToolOutcome,
    ToolPrincipal,
    ToolRegistry,
    derived_idempotency_key,
)
from staffloop.application.ports.identity import (
    ApplicationError,
    RateLimited,
    UnitOfWorkFactory,
)
from staffloop.core.clock import Clock
from staffloop.domain.platform.audit import AuditRecord
from staffloop.infrastructure.security.rate_limit import ToolRateLimiter

IDEMPOTENCY_HEADER_PATTERN = r"^[A-Za-z0-9._:-]{8,128}$"
ASSIGNMENT_SCOPES = frozenset({"interviewer", "task_owner", "candidate_token"})


@dataclass(frozen=True, slots=True)
class ToolEnvelope:
    """The generic SPEC/12 request envelope."""

    arguments: dict[str, Any]
    dry_run: bool = False
    confirm_token: str | None = None
    preview_hash: str | None = None


@dataclass(frozen=True, slots=True)
class GatewayResponse:
    """Wire payload plus the status code the router returns."""

    body: dict[str, Any]
    status_code: int = 200


class InvokeAgentTool:
    """Validate, authorize, preview, confirm and audit one tool call."""

    def __init__(
        self,
        uow_factory: UnitOfWorkFactory,
        *,
        clock: Clock,
        registry: ToolRegistry,
        confirm_tokens: ConfirmTokenService,
        limiter: ToolRateLimiter,
    ) -> None:
        self._uow_factory = uow_factory
        self._clock = clock
        self._registry = registry
        self._confirm_tokens = confirm_tokens
        self._limiter = limiter

    def execute(
        self,
        *,
        principal: ToolPrincipal,
        tool_name: str,
        envelope: ToolEnvelope,
        request_id: str,
        correlation_id: UUID | None,
        idempotency_key: str | None,
    ) -> GatewayResponse:
        tool = self._registry.get(tool_name)
        if tool is None:
            raise ApplicationError("not_found", status=404)
        try:
            self._authorize(tool, principal)
        except ApplicationError as error:
            self._deny(principal, tool, error, request_id=request_id, correlation_id=correlation_id)
            raise
        self._limit(tool, principal)
        context = ToolContext(
            principal=principal,
            request_id=request_id,
            agent_call_id=uuid4(),
            correlation_id=correlation_id,
            idempotency_key=idempotency_key,
        )
        if not tool.two_phase:
            return self._read(tool, context, envelope)
        if envelope.dry_run:
            return self._preview(tool, context, envelope)
        return self._confirm(tool, context, envelope)

    # -- authorization and limits -------------------------------------------------

    def _authorize(self, tool: AgentTool, principal: ToolPrincipal) -> None:
        binding = getattr(tool, "principal_binding", "agent")
        if binding == "offer_token":
            if principal.kind != "offer_token":
                raise ApplicationError("scope_insufficient", status=403)
            effective = principal.scopes
        else:
            if principal.kind != "agent":
                raise ApplicationError("scope_insufficient", status=403)
            effective = principal.profile.grant().scopes | (
                principal.token.scopes & ASSIGNMENT_SCOPES
            )
        if not any(group <= effective for group in tool.scope_groups):
            raise ApplicationError("scope_insufficient", status=403)

    def _limit(self, tool: AgentTool, principal: ToolPrincipal) -> None:
        limit, window = tool.rate_limit
        now = self._clock.now()
        key = (
            f"{principal.token.id}:{tool.name}"
            if principal.kind == "agent"
            else f"offer:{principal.offer_id}:{tool.name}"
        )
        retry_after = self._limiter.retry_after(
            key=key, limit=limit, window_seconds=window, now=now
        )
        if retry_after is not None:
            raise RateLimited(retry_after)
        self._limiter.record(key=key, now=now)

    # -- read ---------------------------------------------------------------------

    def _read(
        self, tool: AgentTool, context: ToolContext, envelope: ToolEnvelope
    ) -> GatewayResponse:
        if (
            envelope.dry_run
            or envelope.confirm_token is not None
            or envelope.preview_hash is not None
        ):
            raise ApplicationError("validation_failed", status=422)
        arguments = tool.validate(envelope.arguments)
        outcome = tool.read(context, arguments)
        audit = self._audit(
            context,
            action=f"agent.{tool.name}",
            tool=tool,
            outcome=outcome,
            success=True,
            extra=dict(outcome.audit_fields) if outcome.audit_fields else None,
        )
        return GatewayResponse(
            body={
                "status": "ok",
                "tool": tool.name,
                "result": dict(outcome.result),
                "audit": audit,
            }
        )

    # -- preview ------------------------------------------------------------------

    def _preview(
        self, tool: AgentTool, context: ToolContext, envelope: ToolEnvelope
    ) -> GatewayResponse:
        if envelope.confirm_token is not None or envelope.preview_hash is not None:
            raise ApplicationError("validation_failed", status=422)
        arguments = tool.validate(envelope.arguments)
        preview = tool.preview(context, arguments)
        arguments_hash = sha256_hex(envelope.arguments)
        issued = self._confirm_tokens.issue(
            organization_id=context.principal.organization_id,
            tool=tool.name,
            arguments_hash=arguments_hash,
            preview_hash=preview.preview_hash,
            agent_token_id=(
                context.principal.token.id if context.principal.kind == "agent" else None
            ),
            offer_token_hash=(
                context.principal.offer_token_hash
                if context.principal.kind == "offer_token"
                else None
            ),
            subject_user_id=(
                context.principal.profile.user_id if context.principal.kind == "agent" else None
            ),
            facts_hash=preview.facts_hash,
            correlation_id=context.correlation_id,
        )
        audit = self._audit(
            context,
            action=f"agent.{tool.name}.preview",
            tool=tool,
            outcome=ToolOutcome(
                result={},
                entity_type="agent_tool",
                trace_id=preview.trace.get("trace_id") if preview.trace else None,
            ),
            success=True,
            extra={
                "arguments_hash": sha256_hex(envelope.arguments),
                "preview_hash": prefixed(preview.preview_hash),
                "facts_hash": preview.facts_hash,
                "confirm_token_id": str(issued.id),
            },
        )
        return GatewayResponse(
            body={
                "status": "preview",
                "tool": tool.name,
                "preview": dict(preview.preview),
                "preview_hash": prefixed(preview.preview_hash),
                "confirm_token": issued.raw,
                "expires_at": issued.expires_at.isoformat(),
                "trace": dict(preview.trace) if preview.trace else None,
                "warnings": list(preview.warnings),
                "audit": audit,
            }
        )

    # -- confirm ------------------------------------------------------------------

    def _confirm(
        self, tool: AgentTool, context: ToolContext, envelope: ToolEnvelope
    ) -> GatewayResponse:
        if envelope.confirm_token is None or envelope.preview_hash is None:
            raise ApplicationError("two_phase_required", status=428)
        if context.idempotency_key is None:
            raise ApplicationError("invalid_idempotency_key", status=400)
        arguments = tool.validate(envelope.arguments)
        arguments_hash = sha256_hex(envelope.arguments)
        inner_key = derived_idempotency_key(context, tool.name)
        if inner_key is None:
            raise ApplicationError("invalid_idempotency_key", status=400)
        token = self._confirm_tokens.lookup(
            raw_token=envelope.confirm_token,
            organization_id=context.principal.organization_id,
        )
        effective = replace(
            context,
            correlation_id=(
                token.correlation_id
                if token is not None and token.correlation_id is not None
                else context.correlation_id
            ),
        )
        with self._uow_factory() as uow:
            replay = uow.idempotency.find_completed(
                principal_id=context.principal.idempotency_principal_id, key=inner_key
            )
        if replay is not None:
            outcome = tool.execute(effective, arguments)
            outcome = replace(outcome, replayed=True)
            audit = self._audit(
                effective,
                action=f"agent.{tool.name}.confirm",
                tool=tool,
                outcome=outcome,
                success=True,
                extra={
                    "arguments_hash": arguments_hash,
                    "replayed": True,
                    "idempotency_key_hash": sha256_hex(context.idempotency_key),
                    **(dict(outcome.audit_fields) if outcome.audit_fields else {}),
                },
            )
            return GatewayResponse(
                body={
                    "status": "applied",
                    "tool": tool.name,
                    "result": dict(outcome.result),
                    "audit": audit,
                    "idempotency": {"replayed": True},
                }
            )
        try:
            claimed = self._confirm_tokens.claim(
                raw_token=envelope.confirm_token,
                organization_id=context.principal.organization_id,
                tool=tool.name,
                arguments_hash=arguments_hash,
                preview_hash=_strip_prefix(envelope.preview_hash),
                agent_token_id=(
                    context.principal.token.id if context.principal.kind == "agent" else None
                ),
                offer_token_hash=(
                    context.principal.offer_token_hash
                    if context.principal.kind == "offer_token"
                    else None
                ),
                subject_user_id=(
                    context.principal.profile.user_id if context.principal.kind == "agent" else None
                ),
            )
        except ApplicationError as error:
            self._audit(
                effective,
                action=f"agent.{tool.name}.confirm",
                tool=tool,
                outcome=ToolOutcome(result={}),
                success=False,
                error_code=error.code,
                extra={"arguments_hash": arguments_hash},
            )
            raise
        effective = replace(
            effective,
            correlation_id=claimed.correlation_id or effective.correlation_id,
        )
        try:
            revalidated = tool.preview(effective, arguments)
        except Exception:
            self._confirm_tokens.release(token_id=claimed.id)
            raise
        if revalidated.preview_hash != claimed.preview_hash:
            self._confirm_tokens.release(token_id=claimed.id)
            self._audit(
                effective,
                action=f"agent.{tool.name}.confirm",
                tool=tool,
                outcome=ToolOutcome(result={}),
                success=False,
                error_code="preview_stale",
                extra={
                    "arguments_hash": sha256_hex(envelope.arguments),
                    "preview_hash": prefixed(revalidated.preview_hash),
                },
            )
            raise ApplicationError("preview_stale", status=409)
        try:
            outcome = tool.execute(effective, arguments)
        except Exception:
            self._confirm_tokens.release(token_id=claimed.id)
            raise
        audit = self._audit(
            effective,
            action=f"agent.{tool.name}.confirm",
            tool=tool,
            outcome=outcome,
            success=True,
            extra={
                "arguments_hash": sha256_hex(envelope.arguments),
                "preview_hash": prefixed(claimed.preview_hash),
                "idempotency_key_hash": sha256_hex(context.idempotency_key),
                **(dict(outcome.audit_fields) if outcome.audit_fields else {}),
            },
        )
        return GatewayResponse(
            body={
                "status": "applied",
                "tool": tool.name,
                "result": dict(outcome.result),
                "audit": audit,
                "idempotency": {"replayed": outcome.replayed},
            }
        )

    # -- audit --------------------------------------------------------------------

    def _deny(
        self,
        principal: ToolPrincipal,
        tool: AgentTool,
        error: ApplicationError,
        *,
        request_id: str,
        correlation_id: UUID | None,
    ) -> None:
        """Audit an authorization denial (SPEC/12 `audit: every_call`, SPEC/13 §11)."""
        now = self._clock.now()
        is_agent = principal.kind == "agent"
        state: dict[str, Any] = {
            "tool": tool.name,
            "tool_version": tool.version,
            "agent_call_id": str(uuid4()),
        }
        if not is_agent:
            state["public_token"] = True
            state["offer_id"] = str(principal.offer_id)
        with self._uow_factory() as uow:
            record = AuditRecord(
                organization_id=principal.organization_id,
                action=f"agent.{tool.name}",
                entity_type="agent_tool",
                actor_type="agent",
                agent_token_id=principal.token.id if is_agent else None,
                on_behalf_of_user_id=principal.profile.user_id if is_agent else None,
                actor_role=principal.profile.primary_role_code if is_agent else None,
                occurred_at=now,
                request_id=request_id,
                correlation_id=correlation_id,
                outcome="denied",
                error_code=error.code,
                after_state=state,
            )
            uow.audit.append(record)
            uow.commit()

    def _audit(
        self,
        context: ToolContext,
        *,
        action: str,
        tool: AgentTool,
        outcome: ToolOutcome,
        success: bool,
        extra: dict[str, Any] | None = None,
        error_code: str | None = None,
    ) -> dict[str, Any]:
        now = self._clock.now()
        principal = context.principal
        is_agent = principal.kind == "agent"
        actor_user_id = principal.profile.user_id if is_agent else None
        actor_role = principal.profile.primary_role_code if is_agent else None
        state: dict[str, Any] = {
            "tool": tool.name,
            "tool_version": tool.version,
            "agent_call_id": str(context.agent_call_id),
            **(extra or {}),
        }
        if not is_agent:
            state["public_token"] = True
            state["offer_id"] = str(principal.offer_id)
        with self._uow_factory() as uow:
            record = AuditRecord(
                organization_id=principal.organization_id,
                action=action,
                entity_type=outcome.entity_type or "agent_tool",
                actor_type="agent",
                agent_token_id=principal.token.id if is_agent else None,
                on_behalf_of_user_id=actor_user_id,
                actor_role=actor_role,
                occurred_at=now,
                entity_id=outcome.entity_id,
                request_id=context.request_id,
                correlation_id=context.correlation_id,
                trace_id=outcome.trace_id,
                outcome="success" if success else "error",
                error_code=error_code,
                after_state=state,
            )
            entry = uow.audit.append(record)
            uow.commit()
        structlog.get_logger(__name__).info(
            "agent.tool",
            action=action,
            tool=tool.name,
            tool_version=tool.version,
            agent_call_id=str(context.agent_call_id),
            correlation_id=str(context.correlation_id) if context.correlation_id else None,
            principal_kind=principal.kind,
            agent_token_id=str(principal.token.id) if is_agent else None,
            offer_id=str(principal.offer_id) if not is_agent else None,
            outcome=record.outcome,
        )
        return {
            "audit_id": str(record.id),
            "hash": entry.entry_hash,
            "recorded_at": now.isoformat(),
            "actor_user_id": str(actor_user_id) if actor_user_id else None,
            "actor_role": actor_role,
            "action": action,
            "entity_type": record.entity_type,
            "outcome": record.outcome,
        }


def _strip_prefix(value: str) -> str:
    return value[7:] if value.startswith("sha256:") else value
