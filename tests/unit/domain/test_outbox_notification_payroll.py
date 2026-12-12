"""Outbox retry/DLQ policy, notifications and payroll row mapping (T06)."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from uuid import UUID, uuid4

import pytest

from staffloop.domain.absences.absence_type import AbsenceCode
from staffloop.domain.documents_notifications.notification import (
    Notification,
    NotificationChannel,
    NotificationState,
)
from staffloop.domain.documents_notifications.payroll import (
    PayrollExportRow,
    borderou_period,
    pay_code_for_absence,
)
from staffloop.domain.platform.outbox import (
    DeadLetterEvent,
    OutboxEvent,
    OutboxStatus,
    backoff_delay,
)
from staffloop.domain.shared.errors import InvalidTransition, InvariantViolation

NOW = datetime(2026, 6, 15, 9, 0, tzinfo=UTC)
ORG_ID = UUID("01000000-0000-4000-8000-000000000001")
EVENT_ID = UUID("22000000-0000-4000-8000-000000000010")
OUTBOX_ID = UUID("28000000-0000-4000-8000-000000000010")
AGGREGATE_ID = UUID("14000000-0000-4000-8000-000000000001")

pytestmark = pytest.mark.unit


def pending_outbox(**overrides: object) -> OutboxEvent:
    values: dict[str, object] = {
        "outbox_id": OUTBOX_ID,
        "organization_id": ORG_ID,
        "event_id": EVENT_ID,
        "aggregate_type": "request",
        "aggregate_id": AGGREGATE_ID,
        "event_type": "request.routed",
        "payload": {"status": "pending_manager"},
        "headers": {"correlation_id": "req-1"},
        "available_at": NOW,
        "now": NOW,
    }
    values.update(overrides)
    return OutboxEvent.create_pending(**values)  # type: ignore[arg-type]


def test_new_outbox_event_is_pending() -> None:
    event = pending_outbox()

    assert event.status is OutboxStatus.PENDING
    assert event.attempts == 0
    assert event.max_attempts == 5
    assert event.event_id == EVENT_ID


def test_claim_publish_clears_the_lock() -> None:
    event = pending_outbox()
    event.claim(worker="worker-1", now=NOW)
    assert event.status is OutboxStatus.PROCESSING
    assert event.locked_by == "worker-1"

    event.mark_published(now=NOW + timedelta(seconds=1))
    assert event.status is OutboxStatus.PUBLISHED
    assert event.published_at == NOW + timedelta(seconds=1)
    assert event.locked_by is None


def test_claim_refuses_an_event_that_is_not_due() -> None:
    event = pending_outbox()
    event.claim(worker="worker-1", now=NOW)
    event.record_failure(now=NOW, error="timeout", error_code="timeout")

    assert event.status is OutboxStatus.FAILED
    assert event.available_at > NOW
    with pytest.raises(InvalidTransition) as raised:
        event.claim(worker="worker-2", now=NOW)
    assert raised.value.code == "outbox.claim.not_due"


def test_failure_backoff_grows_and_is_deterministic() -> None:
    first = backoff_delay(attempts=1, base_seconds=2, cap_seconds=60, event_id=EVENT_ID)
    again = backoff_delay(attempts=1, base_seconds=2, cap_seconds=60, event_id=EVENT_ID)
    fifth = backoff_delay(attempts=5, base_seconds=2, cap_seconds=60, event_id=EVENT_ID)

    assert first == again
    assert timedelta(0) <= first <= timedelta(seconds=2)
    assert fifth <= timedelta(seconds=60)


def test_five_failures_move_the_event_to_the_dead_letter() -> None:
    event = pending_outbox()
    for attempt in range(1, 6):
        event.claim(worker="worker-1", now=NOW)
        event.record_failure(now=NOW, error="smtp down", error_code="smtp_timeout")
        if attempt < 5:
            assert event.status is OutboxStatus.FAILED
            event.available_at = NOW

    assert event.status is OutboxStatus.DEAD
    assert event.attempts == 5
    assert event.last_error == "smtp down"

    letter = DeadLetterEvent.from_outbox(
        event,
        letter_id=uuid4(),
        now=NOW,
        error_code="smtp_timeout",
    )
    assert letter.outbox_event_id == event.id
    assert letter.attempts == 5
    assert letter.error_message == "smtp down"


def test_failure_requires_an_error_message() -> None:
    event = pending_outbox()
    event.claim(worker="worker-1", now=NOW)

    with pytest.raises(InvariantViolation) as raised:
        event.record_failure(now=NOW, error=" ", error_code="timeout")
    assert raised.value.code == "outbox.error.required"


def test_notification_queue_and_delivery_states() -> None:
    notification = Notification.queue(
        notification_id=uuid4(),
        organization_id=ORG_ID,
        recipient_user_id=uuid4(),
        channel=NotificationChannel.IN_APP,
        template_key="notification.leave.conflict",
        locale="ru",
        payload={"request_id": str(AGGREGATE_ID)},
        related_entity_type="request",
        related_entity_id=AGGREGATE_ID,
        now=NOW,
    )

    assert notification.state is NotificationState.QUEUED
    notification.mark_sent(now=NOW + timedelta(seconds=1))
    assert notification.state is NotificationState.SENT
    notification.mark_read(now=NOW + timedelta(minutes=1))
    assert notification.state is NotificationState.READ


def test_notification_cannot_be_read_before_delivery() -> None:
    notification = Notification.queue(
        notification_id=uuid4(),
        organization_id=ORG_ID,
        recipient_user_id=uuid4(),
        channel=NotificationChannel.EMAIL,
        template_key="notification.leave.conflict",
        locale="en",
        payload={},
        now=NOW,
    )

    with pytest.raises(InvalidTransition) as raised:
        notification.mark_read(now=NOW)
    assert raised.value.code == "notification.read.before_send"


def test_failed_notification_records_the_error_and_count() -> None:
    notification = Notification.queue(
        notification_id=uuid4(),
        organization_id=ORG_ID,
        recipient_user_id=uuid4(),
        channel=NotificationChannel.EMAIL,
        template_key="notification.sick.recorded",
        locale="ro",
        payload={},
        now=NOW,
    )

    notification.mark_failed(now=NOW, error="smtp timeout")

    assert notification.state is NotificationState.FAILED
    assert notification.failure_count == 1
    assert notification.last_error == "smtp timeout"


def test_pay_code_mapping_and_period() -> None:
    assert pay_code_for_absence(AbsenceCode.ANNUAL) == "ANN"
    assert pay_code_for_absence(AbsenceCode.MATERNITY) == "MAT"
    assert pay_code_for_absence(AbsenceCode.PARENTAL_PAID) == "PAR_PAID"
    assert pay_code_for_absence(AbsenceCode.PARENTAL_UNPAID) == "PAR_UNPAID"
    assert pay_code_for_absence(AbsenceCode.UNPAID) == "UNPAID"
    assert pay_code_for_absence(AbsenceCode.TIME_OFF) == "TIMEOFF"
    assert borderou_period(date(2026, 3, 16)) == date(2026, 3, 1)


def test_payroll_row_is_month_quantised_and_non_negative() -> None:
    row = PayrollExportRow.for_absence(
        row_id=uuid4(),
        organization_id=ORG_ID,
        employee_id=uuid4(),
        absence_id=uuid4(),
        absence_type_code=AbsenceCode.ANNUAL,
        starts_on=date(2026, 3, 16),
        days=Decimal("3"),
        description="annual leave",
        now=NOW,
    )

    assert row.period_month == date(2026, 3, 1)
    assert row.export_kind == "borderou"
    assert row.pay_code == "ANN"
    assert row.days == Decimal("3")

    with pytest.raises(InvariantViolation) as raised:
        PayrollExportRow.for_absence(
            row_id=uuid4(),
            organization_id=ORG_ID,
            employee_id=uuid4(),
            absence_id=uuid4(),
            absence_type_code=AbsenceCode.ANNUAL,
            starts_on=date(2026, 3, 16),
            days=Decimal("-1"),
            now=NOW,
        )
    assert raised.value.code == "payroll.days.invalid"


def test_outbox_validation_and_state_guards() -> None:
    with pytest.raises(InvariantViolation):
        OutboxEvent.create_pending(
            outbox_id=OUTBOX_ID,
            organization_id=ORG_ID,
            aggregate_type="request",
            aggregate_id=AGGREGATE_ID,
            event_type="request.submitted",
            payload={},
            available_at=datetime(2026, 6, 15, 9, 0),
            now=datetime(2026, 6, 15, 9, 0),
        )
    event = pending_outbox()
    with pytest.raises(InvalidTransition):
        event.mark_published(now=NOW)
    with pytest.raises(InvalidTransition):
        event.record_failure(now=NOW, error="x", error_code="x")
    with pytest.raises(InvariantViolation):
        event.claim(worker=" ", now=NOW)
    with pytest.raises(InvalidTransition):
        DeadLetterEvent.from_outbox(
            event,
            letter_id=uuid4(),
            now=NOW,
            error_code="x",
        )

    event.claim(worker="worker-1", now=NOW)
    with pytest.raises(InvalidTransition):
        event.claim(worker="worker-2", now=NOW)
    with pytest.raises(InvariantViolation):
        event.record_failure(now=NOW, error=" ", error_code="timeout")
    event.mark_published(now=NOW)
    with pytest.raises(InvalidTransition):
        event.require_pending_retry()


def test_notification_validation_and_terminal_guards() -> None:
    with pytest.raises(InvariantViolation):
        Notification.queue(
            notification_id=uuid4(),
            organization_id=ORG_ID,
            recipient_user_id=uuid4(),
            channel=NotificationChannel.EMAIL,
            template_key="wrong",
            locale="ru",
            payload={},
            now=NOW,
        )
    with pytest.raises(InvariantViolation):
        Notification.queue(
            notification_id=uuid4(),
            organization_id=ORG_ID,
            recipient_user_id=uuid4(),
            channel=NotificationChannel.EMAIL,
            template_key="notification.x",
            locale="de",
            payload={},
            now=NOW,
        )
    notification = Notification.queue(
        notification_id=uuid4(),
        organization_id=ORG_ID,
        recipient_user_id=uuid4(),
        channel=NotificationChannel.EMAIL,
        template_key="notification.x",
        locale="en",
        payload={},
        now=NOW,
    )
    notification.mark_sent(now=NOW)
    notification.mark_sent(now=NOW + timedelta(seconds=1))
    notification.mark_read(now=NOW + timedelta(seconds=2))
    notification.mark_read(now=NOW + timedelta(seconds=3))
    assert notification.version == 2
    with pytest.raises(InvalidTransition):
        notification.mark_failed(now=NOW, error="late")


def test_payroll_validation_and_sick_row_filtering() -> None:
    with pytest.raises(InvariantViolation):
        PayrollExportRow.for_absence(
            row_id=uuid4(),
            organization_id=ORG_ID,
            employee_id=uuid4(),
            absence_id=uuid4(),
            absence_type_code=AbsenceCode.ANNUAL,
            starts_on=datetime(2026, 3, 16, 9, 0),
            days=Decimal("3"),
            now=datetime(2026, 6, 15, 9, 0),
        )
    with pytest.raises(InvariantViolation):
        PayrollExportRow.for_absence(
            row_id=uuid4(),
            organization_id=ORG_ID,
            employee_id=uuid4(),
            absence_id=uuid4(),
            absence_type_code=AbsenceCode.SICK,
            starts_on=date(2026, 3, 16),
            days=Decimal("3"),
            now=NOW,
        )
    rows = PayrollExportRow.sick_rows(
        row_id_employer=uuid4(),
        row_id_cnas=uuid4(),
        organization_id=ORG_ID,
        employee_id=uuid4(),
        absence_id=uuid4(),
        starts_on=date(2026, 3, 16),
        employer_days=Decimal("0"),
        cnas_days=Decimal("2"),
        now=NOW,
    )
    assert len(rows) == 1
    assert rows[0].pay_code == "SICK_CNAS"
