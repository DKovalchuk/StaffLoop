"""Typed contracts shared by the agent tools and the gateway."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Literal, Protocol
from uuid import UUID

from staffloop.application.identity.agent_tokens import AgentPrincipal, AgentToken
from staffloop.application.ports.identity import ApplicationError


@dataclass(frozen=True, slots=True)
class ToolPrincipal:
    kind: Literal["agent", "offer_token"]
    organization_id: UUID
    scopes: frozenset[str]
    agent: AgentPrincipal | None = None
    offer_id: UUID | None = None
    offer_token_hash: str | None = None
    candidate_id: UUID | None = None

    @classmethod
    def from_agent(cls, principal: AgentPrincipal) -> ToolPrincipal:
        return cls(
            kind="agent",
            organization_id=principal.profile.organization_id,
            scopes=frozenset(),
            agent=principal,
        )

    @classmethod
    def from_offer(
        cls,
        *,
        organization_id: UUID,
        offer_id: UUID,
        offer_token_hash: str,
        candidate_id: UUID,
    ) -> ToolPrincipal:
        return cls(
            kind="offer_token",
            organization_id=organization_id,
            scopes=frozenset({"candidate_token"}),
            offer_id=offer_id,
            offer_token_hash=offer_token_hash,
            candidate_id=candidate_id,
        )

    @property
    def profile(self) -> Any:
        if self.agent is None:
            raise ApplicationError("scope_insufficient", status=403)
        return self.agent.profile

    @property
    def token(self) -> AgentToken:
        if self.agent is None:
            raise ApplicationError("scope_insufficient", status=403)
        return self.agent.token

    @property
    def idempotency_principal_id(self) -> UUID:
        if self.agent is not None:
            return self.agent.profile.user_id
        assert self.candidate_id is not None
        return self.candidate_id

    @property
    def idempotency_scope(self) -> str:
        if self.agent is not None:
            return str(self.agent.token.id)
        assert self.offer_id is not None
        return f"offer:{self.offer_id}"


@dataclass(frozen=True, slots=True)
class ToolContext:
    """Authenticated call context; no ambient mutable state."""

    principal: ToolPrincipal
    request_id: str
    agent_call_id: UUID
    correlation_id: UUID | None = None
    idempotency_key: str | None = None
    arguments_hash: str | None = None


@dataclass(frozen=True, slots=True)
class ToolPreview:
    """A side-effect-free preview with the hashes that bind the confirm call."""

    preview: Mapping[str, Any]
    preview_hash: str
    policy_version: int | None = None
    facts_hash: str | None = None
    trace: Mapping[str, Any] | None = None
    warnings: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class ToolOutcome:
    """The applied or read result plus audit identity."""

    result: Mapping[str, Any]
    entity_type: str | None = None
    entity_id: UUID | None = None
    trace_id: str | None = None
    warnings: tuple[str, ...] = ()
    replayed: bool = False
    audit_fields: Mapping[str, Any] | None = None


class AgentTool(Protocol):
    """One tool in the registry; read tools implement ``read`` only."""

    name: str
    version: str
    two_phase: bool
    scope_groups: tuple[frozenset[str], ...]
    rate_limit: tuple[int, int]

    def validate(self, arguments: Mapping[str, Any]) -> Any:
        """Validate and type the tool arguments; raise ``validation_failed``."""

    def preview(self, context: ToolContext, arguments: Any) -> ToolPreview:
        """Compute a side-effect-free preview (mutating tools only)."""

    def execute(self, context: ToolContext, arguments: Any) -> ToolOutcome:
        """Apply the mutation exactly once (mutating tools only)."""

    def read(self, context: ToolContext, arguments: Any) -> ToolOutcome:
        """Run a read-only tool."""


def validation_error(detail: str) -> ApplicationError:
    """A stable 422 for a tool input that does not match its schema."""
    return ApplicationError("validation_failed", status=422)


class ToolRegistry:
    """Name → tool mapping; duplicates are a programming error."""

    def __init__(self) -> None:
        self._tools: dict[str, AgentTool] = {}

    def register(self, tool: AgentTool) -> None:
        if tool.name in self._tools:
            raise ValueError(f"duplicate agent tool: {tool.name}")
        self._tools[tool.name] = tool

    def get(self, name: str) -> AgentTool | None:
        return self._tools.get(name)

    def names(self) -> tuple[str, ...]:
        return tuple(sorted(self._tools))


def derived_idempotency_key(context: ToolContext, tool_name: str) -> str | None:
    """The internal key passed to the transactional use case (D-46)."""
    if context.idempotency_key is None:
        return None
    return f"{context.principal.idempotency_scope}:{tool_name}:{context.idempotency_key}"
