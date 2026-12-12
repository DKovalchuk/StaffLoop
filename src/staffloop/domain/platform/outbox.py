"""Transactional outbox and dead-letter policy (SPEC/02, RELIABILITY.md §6).

An outbox row is written in the same transaction as the aggregate change. A dispatcher claims
due rows, publishes them, and records the attempt. Retries use deterministic exponential
backoff with full jitter; after ``max_attempts`` failures the row becomes a dead letter. The
domain decides the schedule; the adapter owns SQL and locking.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum
from uuid import UUID

from staffloop.domain.shared.entity import Entity
from staffloop.domain.shared.errors import InvalidTransition, InvariantViolation

DEFAULT_MAX_ATTEMPTS = 5
DEFAULT_BASE_SECONDS = 2
DEFAULT_CAP_SECONDS = 60


class OutboxStatus(StrEnum):
    PENDING = "pending"
    PROCESSING = "processing"
    PUBLISHED = "published"
    FAILED = "failed"
    DEAD = "dead"


_CLAIMABLE = frozenset({OutboxStatus.PENDING, OutboxStatus.FAILED})


def backoff_delay(
    *,
    attempts: int,
    base_seconds: int = DEFAULT_BASE_SECONDS,
    cap_seconds: int = DEFAULT_CAP_SECONDS,
    event_id: UUID,
) -> timedelta:
    """Full-jitter exponential backoff, deterministic for a given event and attempt.

    The jitter fraction is derived from SHA-256 of the event id and attempt number so a
    retried dispatch is reproducible in tests while still spreading events in production.
    """
    if attempts < 1:
        raise InvariantViolation("outbox.attempts.invalid")
    if base_seconds < 1 or cap_seconds < 1:
        raise InvariantViolation("outbox.backoff.invalid")
    ceiling = min(cap_seconds, base_seconds * (2 ** (attempts - 1)))
    digest = hashlib.sha256(f"{event_id}:{attempts}".encode()).digest()
    fraction = int.from_bytes(digest[:8], "big") / float(2**64 - 1)
    return timedelta(seconds=ceiling * fraction)


@dataclass(eq=False, kw_only=True)
class OutboxEvent(Entity[UUID]):
    """One pending publication for an aggregate change."""

    organization_id: UUID
    aggregate_type: str
    aggregate_id: UUID
    event_type: str
    payload: dict[str, object]
    headers: dict[str, object]
    status: OutboxStatus
    available_at: datetime
    created_at: datetime
    updated_at: datetime
    attempts: int = 0
    max_attempts: int = DEFAULT_MAX_ATTEMPTS
    event_id: UUID | None = None
    locked_by: str | None = None
    locked_at: datetime | None = None
    last_error: str | None = None
    published_at: datetime | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.status, OutboxStatus):
            raise InvariantViolation("outbox.status.invalid")
        if not self.aggregate_type or not self.event_type:
            raise InvariantViolation("outbox.identity.invalid")
        if not 0 <= self.attempts <= self.max_attempts:
            raise InvariantViolation("outbox.attempts.invalid")
        if self.max_attempts < 1:
            raise InvariantViolation("outbox.max_attempts.invalid")
        if self.status is OutboxStatus.DEAD and not (self.last_error and self.last_error.strip()):
            raise InvariantViolation("outbox.dead.error_required")
        if self.status is OutboxStatus.PUBLISHED and self.published_at is None:
            raise InvariantViolation("outbox.published_at.required")
        for instant in (
            self.available_at,
            self.created_at,
            self.updated_at,
            self.locked_at,
            self.published_at,
        ):
            if instant is not None and instant.tzinfo is None:
                raise InvariantViolation("outbox.instant.naive")
        object.__setattr__(self, "payload", dict(self.payload))
        object.__setattr__(self, "headers", dict(self.headers))

    @classmethod
    def create_pending(
        cls,
        *,
        outbox_id: UUID,
        organization_id: UUID,
        aggregate_type: str,
        aggregate_id: UUID,
        event_type: str,
        payload: dict[str, object],
        available_at: datetime,
        now: datetime,
        event_id: UUID | None = None,
        headers: dict[str, object] | None = None,
        max_attempts: int = DEFAULT_MAX_ATTEMPTS,
    ) -> OutboxEvent:
        if now.tzinfo is None or available_at.tzinfo is None:
            raise InvariantViolation("outbox.instant.naive")
        return cls(
            id=outbox_id,
            organization_id=organization_id,
            aggregate_type=aggregate_type,
            aggregate_id=aggregate_id,
            event_type=event_type,
            payload=payload,
            headers=headers or {},
            status=OutboxStatus.PENDING,
            available_at=available_at,
            max_attempts=max_attempts,
            event_id=event_id,
            created_at=now,
            updated_at=now,
        )

    @property
    def is_due(self) -> bool:
        return self.status in _CLAIMABLE

    def is_claimable(self, now: datetime) -> bool:
        return self.is_due and self.available_at <= now

    def claim(self, *, worker: str, now: datetime) -> None:
        if not worker.strip():
            raise InvariantViolation("outbox.worker.required")
        if now.tzinfo is None:
            raise InvariantViolation("outbox.instant.naive")
        if self.status not in _CLAIMABLE or self.available_at > now:
            raise InvalidTransition(
                "outbox.claim.not_due",
                details={
                    "status": self.status.value,
                    "available_at": self.available_at.isoformat(),
                },
            )
        self.status = OutboxStatus.PROCESSING
        self.locked_by = worker
        self.locked_at = now
        self.updated_at = now
        self.version += 1

    def mark_published(self, *, now: datetime) -> None:
        if self.status is OutboxStatus.PUBLISHED:
            return
        if self.status is not OutboxStatus.PROCESSING:
            raise InvalidTransition(
                "outbox.publish.invalid_source", details={"status": self.status.value}
            )
        self.status = OutboxStatus.PUBLISHED
        self.published_at = now
        self.locked_by = None
        self.locked_at = None
        self.updated_at = now
        self.version += 1

    def record_failure(
        self,
        *,
        now: datetime,
        error: str,
        error_code: str,
        base_seconds: int = DEFAULT_BASE_SECONDS,
        cap_seconds: int = DEFAULT_CAP_SECONDS,
    ) -> None:
        if self.status is not OutboxStatus.PROCESSING:
            raise InvalidTransition(
                "outbox.failure.invalid_source", details={"status": self.status.value}
            )
        if not error.strip() or not error_code.strip():
            raise InvariantViolation("outbox.error.required")
        self.attempts += 1
        self.last_error = error.strip()
        self.locked_by = None
        self.locked_at = None
        self.updated_at = now
        if self.attempts >= self.max_attempts:
            self.status = OutboxStatus.DEAD
        else:
            self.status = OutboxStatus.FAILED
            self.available_at = now + backoff_delay(
                attempts=self.attempts,
                base_seconds=base_seconds,
                cap_seconds=cap_seconds,
                event_id=self.id,
            )
        self.version += 1

    def record_permanent_failure(self, *, now: datetime, error: str, error_code: str) -> None:
        """Move a non-retryable handler failure straight to the dead-letter state."""
        if self.status is not OutboxStatus.PROCESSING:
            raise InvalidTransition(
                "outbox.failure.invalid_source", details={"status": self.status.value}
            )
        if not error.strip() or not error_code.strip():
            raise InvariantViolation("outbox.error.required")
        self.attempts = self.max_attempts
        self.last_error = error.strip()
        self.status = OutboxStatus.DEAD
        self.locked_by = None
        self.locked_at = None
        self.updated_at = now
        self.version += 1

    def require_pending_retry(self) -> None:
        """Guard used by the dead-letter replay command (T11/T14)."""
        if self.status is not OutboxStatus.DEAD:
            raise InvalidTransition("outbox.replay.not_dead", details={"status": self.status.value})

    @classmethod
    def reconstitute(cls, **values: object) -> OutboxEvent:
        return cls(**values)  # type: ignore[arg-type]


@dataclass(eq=False, kw_only=True)
class DeadLetterEvent(Entity[UUID]):
    """Permanent failure record; one per outbox event."""

    organization_id: UUID
    outbox_event_id: UUID
    event_type: str
    payload: dict[str, object]
    error_code: str
    error_message: str
    attempts: int
    failed_at: datetime
    created_at: datetime
    updated_at: datetime
    requeued_at: datetime | None = None
    requeued_by_user_id: UUID | None = None

    def __post_init__(self) -> None:
        if self.attempts < 1:
            raise InvariantViolation("dead_letter.attempts.invalid")
        if not self.error_code.strip() or not self.error_message.strip():
            raise InvariantViolation("dead_letter.error.required")
        if self.failed_at.tzinfo is None:
            raise InvariantViolation("dead_letter.failed_at.naive")
        object.__setattr__(self, "payload", dict(self.payload))

    @classmethod
    def from_outbox(
        cls,
        event: OutboxEvent,
        *,
        letter_id: UUID,
        now: datetime,
        error_code: str,
    ) -> DeadLetterEvent:
        if event.status is not OutboxStatus.DEAD:
            raise InvalidTransition("dead_letter.source.not_dead")
        return cls(
            id=letter_id,
            organization_id=event.organization_id,
            outbox_event_id=event.id,
            event_type=event.event_type,
            payload=event.payload,
            error_code=error_code,
            error_message=event.last_error or "unknown",
            attempts=event.attempts,
            failed_at=now,
            created_at=now,
            updated_at=now,
        )

    @classmethod
    def reconstitute(cls, **values: object) -> DeadLetterEvent:
        return cls(**values)  # type: ignore[arg-type]
