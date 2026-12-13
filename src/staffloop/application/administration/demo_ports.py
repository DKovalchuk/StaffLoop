"""Demo roster data and read port (T07).

Separate from the use case to avoid a circular import with the identity ports.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol
from uuid import UUID


@dataclass(frozen=True, slots=True)
class DemoPersona:
    user_id: UUID
    display_name: str
    email: str
    role_code: str | None
    active: bool


class DemoReadModel(Protocol):
    """Read-only demo roster."""

    def personas(self, *, now: datetime) -> tuple[DemoPersona, ...]: ...


@dataclass(frozen=True, slots=True)
class DemoClockState:
    now: datetime
    virtual: bool
    offset_seconds: int


@dataclass(frozen=True, slots=True)
class DemoLedgerCounters:
    automation_decisions: int
    human_decisions: int
    human_touches: int
    estimated_hr_hours_saved: float


@dataclass(frozen=True, slots=True)
class DemoLedgerEntry:
    at: datetime
    flow: str
    actor_type: str
    action: str
    outcome: str
    request_id: UUID | None


@dataclass(frozen=True, slots=True)
class DemoLedgerView:
    generated_at: datetime
    counters: DemoLedgerCounters
    entries: tuple[DemoLedgerEntry, ...]


class DemoResetPort(Protocol):
    """Destructive demo reset, implemented by the bootstrap adapter."""

    def reset(self) -> Mapping[str, object]: ...


class DemoStateRepository(Protocol):
    """Writable demo-state control row."""

    def state(self, *, now: datetime) -> DemoClockState: ...

    def set_clock(self, *, instant: datetime, now: datetime) -> DemoClockState: ...

    def ledger(self, *, now: datetime) -> DemoLedgerView: ...
