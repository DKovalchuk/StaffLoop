"""SQLAlchemy adapter for the domain event log."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import insert
from sqlalchemy.orm import Session

from staffloop.application.ports.platform import EventLog
from staffloop.domain.shared.events import DomainEvent
from staffloop.infrastructure.db.tables.platform import events


class SqlEventLog(EventLog):
    """Append-only event store; the caller owns the transaction."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def append(self, event: DomainEvent, *, organization_id: UUID) -> None:
        self._session.execute(
            insert(events).values(
                id=event.event_id,
                organization_id=organization_id,
                event_type=event.event_type,
                aggregate_type=event.aggregate_type,
                aggregate_id=event.aggregate_id,
                payload=event.payload,
                actor_user_id=event.actor_id if event.actor_type == "user" else None,
                actor_type=event.actor_type,
                occurred_at=event.occurred_at,
                correlation_id=event.correlation_id,
                causation_id=event.causation_id,
            )
        )
