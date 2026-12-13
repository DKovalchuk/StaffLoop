"""Ports for platform concerns: audit trail and domain event log."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Protocol
from uuid import UUID

from staffloop.domain.platform.audit import AuditEntry, AuditRecord, ChainVerification
from staffloop.domain.shared.errors import DomainError
from staffloop.domain.shared.events import DomainEvent


class AuditLog(Protocol):
    """Append-only, hash-chained audit trail."""

    def append(self, record: AuditRecord) -> AuditEntry:
        """Append a record, linking it to the current chain head."""

    def read_all(self) -> tuple[AuditEntry, ...]:
        """Return the whole chain in sequence order."""

    def verify(self) -> ChainVerification:
        """Verify the stored chain."""


class EventLog(Protocol):
    """Append-only domain event store."""

    def append(self, event: DomainEvent, *, organization_id: UUID) -> None:
        """Persist an event; the caller owns the transaction."""


class IdempotencyConflict(DomainError):
    """The key was reused with a different request or is still in flight."""

    def __init__(self, code: str, *, status: int = 409) -> None:
        self.status = status
        super().__init__(code)


@dataclass(frozen=True, slots=True)
class IdempotencyRecord:
    """A stored completed response or the current in-flight claim."""

    state: str
    response_status: int | None = None
    response_body: Mapping[str, Any] | None = None


class IdempotencyStore(Protocol):
    """Exactly-once mutation guard backed by ``idempotency_keys``."""

    def begin(
        self,
        *,
        organization_id: UUID,
        principal_id: UUID,
        method: str,
        path: str,
        key: str,
        request_hash: str,
        now: datetime,
        ttl: timedelta,
    ) -> IdempotencyRecord | None:
        """Claim the key; return the stored record on replay, None on a fresh claim."""

    def complete(
        self,
        *,
        principal_id: UUID,
        key: str,
        response_status: int,
        response_body: Mapping[str, Any],
        now: datetime,
    ) -> None:
        """Store the completed response for replay."""

    def find_completed(self, *, principal_id: UUID, key: str) -> IdempotencyRecord | None:
        """Return the stored completed response without claiming the key."""
