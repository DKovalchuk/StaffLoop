"""Transactional outbox dispatcher (RELIABILITY.md §6).

The dispatcher claims a batch with SKIP LOCKED, dispatches each event through a handler, and
records success, a transient failure, or a dead letter. Handlers deduplicate on ``event_id``:
a replayed notification is a no-op and a published event is never dispatched again.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Protocol
from uuid import UUID, uuid4

import structlog
from structlog.contextvars import bound_contextvars

from staffloop.application.absences.ports import RequestUnitOfWork, RequestUnitOfWorkFactory
from staffloop.core.clock import Clock
from staffloop.domain.documents_notifications.notification import NotificationChannel
from staffloop.domain.platform.outbox import DeadLetterEvent, OutboxEvent, OutboxStatus


class DispatchError(Exception):
    """A handler failure with a stable code and a retryable flag."""

    def __init__(self, code: str, *, transient: bool = True, detail: str | None = None) -> None:
        self.code = code
        self.transient = transient
        self.detail = detail or code
        super().__init__(self.detail)


class EmailSender(Protocol):
    """Port for the stubbed e-mail transport."""

    def send(self, notification: object) -> None: ...


@dataclass(frozen=True, slots=True)
class DispatchReport:
    claimed: int = 0
    published: int = 0
    failed: int = 0
    dead_lettered: int = 0


Handler = Callable[[RequestUnitOfWork, OutboxEvent], None]


class DispatchOutbox:
    """One claim + dispatch + record cycle."""

    def __init__(
        self,
        uow_factory: RequestUnitOfWorkFactory,
        *,
        clock: Clock,
        email_sender: EmailSender,
        handlers: Mapping[str, Handler] | None = None,
        worker: str = "outbox-dispatcher",
        batch_size: int = 50,
    ) -> None:
        self._uow_factory = uow_factory
        self._clock = clock
        self._email_sender = email_sender
        self._worker = worker
        self._batch_size = batch_size
        self._handlers: dict[str, Handler] = {"notification.queued": self._deliver_notification}
        if handlers:
            self._handlers.update(handlers)

    def execute(self) -> DispatchReport:
        now = self._clock.now()
        job_run_id = uuid4()
        with self._uow_factory() as uow:
            events = uow.outbox.claim_due(worker=self._worker, now=now, batch_size=self._batch_size)
            published = 0
            failed = 0
            dead = 0
            for event in events:
                handler = self._handlers.get(event.event_type)
                with bound_contextvars(
                    job_run_id=str(job_run_id),
                    correlation_id=_header_value(event, "correlation_id"),
                    causation_id=_header_value(event, "causation_id"),
                ):
                    try:
                        if handler is None:
                            if event.event_type.startswith(
                                ("request.", "absence.", "approval.", "decision.")
                            ):
                                handler = _noop
                            else:
                                raise DispatchError("outbox.handler_missing", transient=False)
                        handler(uow, event)
                    except DispatchError as error:
                        if error.transient:
                            event.record_failure(
                                now=now,
                                error=error.detail,
                                error_code=error.code,
                            )
                        else:
                            event.record_permanent_failure(
                                now=now,
                                error=error.detail,
                                error_code=error.code,
                            )
                        failed += 1
                        if event.status is OutboxStatus.DEAD:
                            dead += 1
                            uow.outbox.add_dead_letter(
                                DeadLetterEvent.from_outbox(
                                    event,
                                    letter_id=uuid4(),
                                    now=now,
                                    error_code=error.code,
                                )
                            )
                    except Exception as error:  # noqa: BLE001 - handler isolation
                        event.record_failure(
                            now=now,
                            error=f"{type(error).__name__}: {error}",
                            error_code="outbox.handler_error",
                        )
                        failed += 1
                        if event.status is OutboxStatus.DEAD:
                            dead += 1
                            uow.outbox.add_dead_letter(
                                DeadLetterEvent.from_outbox(
                                    event,
                                    letter_id=uuid4(),
                                    now=now,
                                    error_code="outbox.handler_error",
                                )
                            )
                    else:
                        event.mark_published(now=now)
                        published += 1
                uow.outbox.save(event)
            uow.commit()
            structlog.get_logger(__name__).info(
                "outbox.dispatch",
                job_run_id=str(job_run_id),
                claimed=len(events),
                published=published,
                failed=failed,
                dead_lettered=dead,
            )
            return DispatchReport(
                claimed=len(events),
                published=published,
                failed=failed,
                dead_lettered=dead,
            )

    def _deliver_notification(self, uow: RequestUnitOfWork, event: OutboxEvent) -> None:
        notification_id = event.payload.get("notification_id")
        if not isinstance(notification_id, str):
            raise DispatchError("outbox.payload_invalid", transient=False)
        notification = uow.notifications.get(UUID(notification_id))
        if notification is None:
            raise DispatchError("outbox.notification_missing", transient=False)
        if notification.state.value in {"sent", "read"}:
            return
        if notification.channel is NotificationChannel.EMAIL:
            try:
                self._email_sender.send(notification)
            except Exception as error:  # noqa: BLE001 - the adapter owns the transport
                notification.mark_failed(now=self._clock.now(), error=str(error))
                uow.notifications.save(notification)
                raise DispatchError(
                    "email_delivery_failed", transient=True, detail=str(error)
                ) from error
        notification.mark_sent(now=self._clock.now())
        uow.notifications.save(notification)


def _header_value(event: OutboxEvent, key: str) -> str | None:
    value = event.headers.get(key)
    return str(value) if value else None


def _noop(uow: RequestUnitOfWork, event: OutboxEvent) -> None:
    """Domain events have no Tier-0 local consumer; delivery is the observable effect."""
