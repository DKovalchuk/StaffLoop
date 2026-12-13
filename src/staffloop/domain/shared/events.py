"""Domain event envelope.

Aggregates record events; they never publish them. The application layer collects the events
and writes them to the event store and the outbox inside the same transaction as the state
change. The envelope is transport-agnostic and contains no vendor types.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any
from uuid import UUID

from staffloop.domain.shared.errors import InvariantViolation

_EVENT_TYPE = re.compile(r"^[a-z_]+\.[a-z_]+$")


@dataclass(frozen=True, slots=True, kw_only=True)
class DomainEvent:
    """Immutable record of something that happened in the domain."""

    event_id: UUID
    event_type: str
    event_version: int
    occurred_at: datetime
    aggregate_type: str
    aggregate_id: UUID
    aggregate_version: int
    actor_id: UUID | None = None
    actor_type: str = "system"
    trace_id: str | None = None
    correlation_id: UUID | None = None
    causation_id: UUID | None = None
    payload: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not _EVENT_TYPE.match(self.event_type):
            raise InvariantViolation(
                "event.type.invalid",
                details={"event_type": self.event_type},
            )
        if self.event_version < 1:
            raise InvariantViolation(
                "event.version.invalid",
                details={"event_version": self.event_version},
            )
        if self.occurred_at.tzinfo is None:
            raise InvariantViolation("event.occurred_at.naive")
        if self.actor_type not in {"user", "agent", "system"}:
            raise InvariantViolation(
                "event.actor_type.invalid",
                details={"actor_type": self.actor_type},
            )
        if not self.aggregate_type:
            raise InvariantViolation("event.aggregate_type.empty")
        # Defensive copy: a frozen dataclass must not expose a mutable mapping it owns.
        object.__setattr__(self, "payload", dict(self.payload))
