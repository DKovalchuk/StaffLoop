"""SQLAlchemy notification repository."""

from __future__ import annotations

from typing import Any, cast
from uuid import UUID

from sqlalchemy import insert, select, update
from sqlalchemy.engine import CursorResult
from sqlalchemy.orm import Session

from staffloop.domain.documents_notifications.notification import Notification
from staffloop.domain.shared.errors import ConcurrencyConflict
from staffloop.infrastructure.db.mappers.notification import (
    notification_to_domain,
    notification_to_row,
)
from staffloop.infrastructure.db.tables.documents import notifications


class SqlNotificationRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def add(self, notification: Notification) -> None:
        self._session.execute(insert(notifications).values(**notification_to_row(notification)))
        self._session.flush()

    def save(self, notification: Notification) -> None:
        values = notification_to_row(notification)
        values.pop("id", None)
        result = cast(
            "CursorResult[Any]",
            self._session.execute(
                update(notifications).where(notifications.c.id == notification.id).values(**values)
            ),
        )
        if result.rowcount == 0:
            raise ConcurrencyConflict("notification.missing")
        self._session.flush()

    def get(self, notification_id: UUID) -> Notification | None:
        row = self._session.execute(
            select(notifications).where(notifications.c.id == notification_id)
        ).one_or_none()
        return notification_to_domain(row) if row is not None else None

    def list_for_recipient(self, user_id: UUID, *, limit: int = 50) -> tuple[Notification, ...]:
        rows = self._session.execute(
            select(notifications)
            .where(notifications.c.recipient_user_id == user_id)
            .order_by(notifications.c.queued_at.desc(), notifications.c.id)
            .limit(limit)
        ).all()
        return tuple(notification_to_domain(row) for row in rows)
