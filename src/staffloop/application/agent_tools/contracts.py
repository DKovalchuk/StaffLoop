"""Typed contracts shared by the agent tools and the gateway."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Protocol
from uuid import UUID

from staffloop.application.identity.agent_tokens import AgentPrincipal
from staffloop.application.ports.identity import ApplicationError


@dataclass(frozen=True, slots=True)
class ToolContext:
    """Authenticated call context; no ambient mutable state."""

    principal: AgentPrincipal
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
    return f"{context.principal.token.id}:{tool_name}:{context.idempotency_key}"
