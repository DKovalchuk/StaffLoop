"""Notification record (SPEC/02 documents_notifications).

Delivery state is expressed by timestamps: queued, sent, read, failed. Transport is a stub in
Tier-0: the outbox handler marks an in-app row sent and the e-mail adapter refuses to make a
network call. Template rendering and localized copy belong to T12; T06 stores the template
key and an opaque payload only.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from uuid import UUID

from staffloop.domain.shared.entity import Entity
from staffloop.domain.shared.errors import InvalidTransition, InvariantViolation

LOCALES = frozenset({"ru", "ro", "en"})


class NotificationChannel(StrEnum):
    IN_APP = "in_app"
    EMAIL = "email"
    PUSH = "push"


class NotificationState(StrEnum):
    QUEUED = "queued"
    SENT = "sent"
    READ = "read"
    FAILED = "failed"


@dataclass(eq=False, kw_only=True)
class Notification(Entity[UUID]):
    """One queued or delivered notification."""

    organization_id: UUID
    recipient_user_id: UUID
    channel: NotificationChannel
    template_key: str
    locale: str
    payload: dict[str, object]
    queued_at: datetime
    created_at: datetime
    updated_at: datetime
    subject: str | None = None
    body: str | None = None
    related_entity_type: str | None = None
    related_entity_id: UUID | None = None
    sent_at: datetime | None = None
    read_at: datetime | None = None
    failed_at: datetime | None = None
    failure_count: int = 0
    last_error: str | None = None

    def __post_init__(self) -> None:
        if self.channel not in NotificationChannel:
            raise InvariantViolation("notification.channel.invalid")
        if not self.template_key.startswith("notification."):
            raise InvariantViolation("notification.template_key.invalid")
        if self.locale not in LOCALES:
            raise InvariantViolation("notification.locale.invalid")
        if self.read_at is not None and self.sent_at is None:
            raise InvariantViolation("notification.read.before_send")
        if self.failed_at is not None and not (self.last_error and self.last_error.strip()):
            raise InvariantViolation("notification.failed.error_required")
        if self.failure_count < 0:
            raise InvariantViolation("notification.failure_count.invalid")
        for instant in (
            self.queued_at,
            self.created_at,
            self.updated_at,
            self.sent_at,
            self.read_at,
            self.failed_at,
        ):
            if instant is not None and instant.tzinfo is None:
                raise InvariantViolation("notification.instant.naive")
        object.__setattr__(self, "payload", dict(self.payload))

    @classmethod
    def queue(
        cls,
        *,
        notification_id: UUID,
        organization_id: UUID,
        recipient_user_id: UUID,
        channel: NotificationChannel,
        template_key: str,
        locale: str,
        payload: dict[str, object],
        now: datetime,
        subject: str | None = None,
        body: str | None = None,
        related_entity_type: str | None = None,
        related_entity_id: UUID | None = None,
    ) -> Notification:
        if now.tzinfo is None:
            raise InvariantViolation("notification.instant.naive")
        return cls(
            id=notification_id,
            organization_id=organization_id,
            recipient_user_id=recipient_user_id,
            channel=channel,
            template_key=template_key,
            locale=locale,
            payload=payload,
            subject=subject,
            body=body,
            related_entity_type=related_entity_type,
            related_entity_id=related_entity_id,
            queued_at=now,
            created_at=now,
            updated_at=now,
        )

    @property
    def state(self) -> NotificationState:
        if self.read_at is not None:
            return NotificationState.READ
        if self.failed_at is not None:
            return NotificationState.FAILED
        if self.sent_at is not None:
            return NotificationState.SENT
        return NotificationState.QUEUED

    def mark_sent(self, *, now: datetime) -> None:
        if self.sent_at is not None:
            return
        self.sent_at = now
        self.failed_at = None
        self.last_error = None
        self.updated_at = now
        self.version += 1

    def mark_failed(self, *, now: datetime, error: str) -> None:
        if not error.strip():
            raise InvariantViolation("notification.error.required")
        if self.sent_at is not None:
            raise InvalidTransition("notification.failed.after_send")
        self.failed_at = now
        self.failure_count += 1
        self.last_error = error.strip()
        self.updated_at = now
        self.version += 1

    def mark_read(self, *, now: datetime) -> None:
        if self.read_at is not None:
            return
        if self.sent_at is None:
            raise InvalidTransition("notification.read.before_send")
        self.read_at = now
        self.updated_at = now
        self.version += 1

    @classmethod
    def reconstitute(cls, **values: object) -> Notification:
        return cls(**values)  # type: ignore[arg-type]
