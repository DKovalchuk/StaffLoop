"""Entity and aggregate root kernel.

Aggregates own their invariants and record domain events. They do not publish events, read
the clock, or perform I/O: the application layer supplies instants and collects events.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from staffloop.domain.shared.events import DomainEvent


@dataclass(eq=False, kw_only=True)
class Entity[IdT]:
    """Base for objects with identity and optimistic-lock version."""

    id: IdT
    version: int = 0


@dataclass(eq=False, kw_only=True)
class AggregateRoot[IdT](Entity[IdT]):
    """Consistency boundary that records domain events."""

    _events: list[DomainEvent] = field(default_factory=list, init=False, repr=False, compare=False)

    def record(self, event: DomainEvent) -> None:
        """Record an event to be published after the transaction commits."""
        if event.aggregate_id != self.id:
            raise ValueError("event aggregate id does not match the aggregate")
        self._events.append(event)

    def pull_events(self) -> tuple[DomainEvent, ...]:
        """Return recorded events and clear the buffer."""
        events = tuple(self._events)
        self._events.clear()
        return events

    @property
    def has_events(self) -> bool:
        """True when the aggregate has events that were not pulled yet."""
        return bool(self._events)
