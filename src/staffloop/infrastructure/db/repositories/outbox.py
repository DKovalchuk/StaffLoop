"""SQLAlchemy outbox repository with SKIP LOCKED claim."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import insert, select, update
from sqlalchemy.orm import Session

from staffloop.domain.platform.outbox import (
    DeadLetterEvent,
    OutboxEvent,
    OutboxStatus,
)
from staffloop.infrastructure.db.mappers.outbox import (
    dead_letter_to_domain,
    dead_letter_to_row,
    outbox_to_domain,
    outbox_to_row,
)
from staffloop.infrastructure.db.tables.platform import dead_letter_events, outbox_events


class SqlOutboxRepository:
    """Transactional outbox; the caller owns the transaction and the handler."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def add(self, event: OutboxEvent) -> None:
        self._session.execute(insert(outbox_events).values(**outbox_to_row(event)))
        self._session.flush()

    def claim_due(self, *, worker: str, now: datetime, batch_size: int) -> tuple[OutboxEvent, ...]:
        rows = self._session.execute(
            select(outbox_events)
            .where(
                outbox_events.c.status.in_((OutboxStatus.PENDING.value, OutboxStatus.FAILED.value)),
                outbox_events.c.available_at <= now,
            )
            .order_by(outbox_events.c.available_at, outbox_events.c.id)
            .limit(batch_size)
            .with_for_update(skip_locked=True)
        ).all()
        claimed: list[OutboxEvent] = []
        for row in rows:
            event = outbox_to_domain(row)
            event.claim(worker=worker, now=now)
            self._session.execute(
                update(outbox_events)
                .where(outbox_events.c.id == event.id)
                .values(
                    status=event.status.value,
                    locked_by=event.locked_by,
                    locked_at=event.locked_at,
                    updated_at=event.updated_at,
                    version=event.version,
                )
            )
            claimed.append(event)
        self._session.flush()
        return tuple(claimed)

    def save(self, event: OutboxEvent) -> None:
        values = outbox_to_row(event)
        values.pop("id", None)
        self._session.execute(
            update(outbox_events).where(outbox_events.c.id == event.id).values(**values)
        )
        self._session.flush()

    def add_dead_letter(self, letter: DeadLetterEvent) -> None:
        self._session.execute(insert(dead_letter_events).values(**dead_letter_to_row(letter)))
        self._session.flush()

    def list_dead_letters(self, organization_id: UUID) -> tuple[DeadLetterEvent, ...]:
        rows = self._session.execute(
            select(dead_letter_events)
            .where(dead_letter_events.c.organization_id == organization_id)
            .order_by(dead_letter_events.c.failed_at.desc(), dead_letter_events.c.id)
        ).all()
        return tuple(dead_letter_to_domain(row) for row in rows)
