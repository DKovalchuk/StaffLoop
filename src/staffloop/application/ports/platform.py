"""Ports for platform concerns: audit trail and domain event log."""

from __future__ import annotations

from typing import Protocol
from uuid import UUID

from staffloop.domain.platform.audit import AuditEntry, AuditRecord, ChainVerification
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
