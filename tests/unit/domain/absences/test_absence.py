"""Absence lifecycle and date/count invariants."""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal
from uuid import uuid4

import pytest

from staffloop.domain.absences.absence import Absence, AbsenceStatus
from staffloop.domain.absences.absence_type import AbsenceUnit
from staffloop.domain.shared.errors import InvalidTransition, InvariantViolation

pytestmark = pytest.mark.unit

NOW = datetime(2026, 6, 15, 9, 0, tzinfo=UTC)
IN_RANGE = datetime(2026, 7, 21, 9, 0, tzinfo=UTC)
AFTER = datetime(2026, 7, 25, 9, 0, tzinfo=UTC)
IN_RANGE_DATE = date(2026, 7, 21)
AFTER_DATE = date(2026, 7, 25)
NOW_DATE = date(2026, 6, 15)
ORG = uuid4()
EMPLOYEE = uuid4()
TYPE = uuid4()


def make_absence(**overrides: object) -> Absence:
    values: dict[str, object] = {
        "absence_id": uuid4(),
        "organization_id": ORG,
        "employee_id": EMPLOYEE,
        "absence_type_id": TYPE,
        "starts_on": date(2026, 7, 20),
        "ends_on": date(2026, 7, 24),
        "unit": AbsenceUnit.CALENDAR_DAYS,
        "days_count": Decimal("5"),
        "now": NOW,
    }
    values.update(overrides)
    return Absence.plan(**values)  # type: ignore[arg-type]


def test_plan_records_the_event_and_starts_planned() -> None:
    absence = make_absence()
    assert absence.status is AbsenceStatus.PLANNED
    assert absence.version == 1
    events = absence.pull_events()
    assert [event.event_type for event in events] == ["absence.planned"]
    assert events[0].aggregate_id == absence.id


def test_activate_and_complete() -> None:
    absence = make_absence()
    absence.pull_events()
    absence.activate(now=IN_RANGE, today=IN_RANGE_DATE)
    assert absence.status is AbsenceStatus.ACTIVE
    assert absence.version == 2
    assert [event.event_type for event in absence.pull_events()] == ["absence.activated"]

    absence.complete(now=AFTER, today=AFTER_DATE)
    assert absence.status is AbsenceStatus.COMPLETED
    assert absence.version == 3
    assert [event.event_type for event in absence.pull_events()] == ["absence.completed"]


def test_cancel_is_available_before_completion_and_idempotent_after() -> None:
    absence = make_absence()
    absence.cancel(now=NOW)
    assert absence.status is AbsenceStatus.CANCELLED
    assert absence.version == 2
    absence.cancel(now=NOW)
    assert absence.status is AbsenceStatus.CANCELLED
    assert absence.version == 2


def test_completed_absence_cannot_be_cancelled_or_activated() -> None:
    absence = make_absence()
    absence.activate(now=IN_RANGE, today=IN_RANGE_DATE)
    absence.complete(now=AFTER, today=AFTER_DATE)
    with pytest.raises(InvalidTransition):
        absence.cancel(now=AFTER, reason="correction")
    with pytest.raises(InvalidTransition):
        absence.activate(now=AFTER, today=AFTER_DATE)


def test_dates_and_counts_are_validated() -> None:
    with pytest.raises(InvariantViolation):
        make_absence(ends_on=date(2026, 7, 19))
    with pytest.raises(InvariantViolation):
        make_absence(days_count=Decimal("0"))
    with pytest.raises(InvariantViolation):
        make_absence(days_count=Decimal("-1"))


def test_working_day_unit_requires_matching_day_counts() -> None:
    with pytest.raises(InvariantViolation):
        make_absence(
            unit=AbsenceUnit.WORKING_DAYS,
            days_count=Decimal("5"),
            working_days_count=Decimal("4"),
        )
    absence = make_absence(
        unit=AbsenceUnit.WORKING_DAYS,
        days_count=Decimal("5"),
        working_days_count=Decimal("5"),
    )
    assert absence.days_count == absence.working_days_count


def test_hours_unit_requires_positive_hours() -> None:
    with pytest.raises(InvariantViolation):
        make_absence(unit=AbsenceUnit.HOURS, days_count=Decimal("0"), hours_count=Decimal("0"))
    absence = make_absence(
        unit=AbsenceUnit.HOURS, days_count=Decimal("0"), hours_count=Decimal("4")
    )
    assert absence.hours_count == Decimal("4")


def test_invalid_counts_and_units_are_typed_errors() -> None:
    with pytest.raises(InvariantViolation):
        make_absence(days_count="not-a-number")
    with pytest.raises(InvariantViolation):
        make_absence(unit="calendar")
    with pytest.raises(InvariantViolation):
        make_absence(unit=AbsenceUnit.HOURS, days_count=Decimal("5"), hours_count=Decimal("0"))


def test_activation_is_only_allowed_inside_the_period() -> None:
    absence = make_absence()
    with pytest.raises(InvalidTransition):
        absence.activate(now=NOW, today=NOW_DATE)
    with pytest.raises(InvalidTransition):
        absence.activate(now=AFTER, today=AFTER_DATE)


def test_completion_requires_a_date_after_the_period() -> None:
    absence = make_absence()
    absence.activate(now=IN_RANGE, today=IN_RANGE_DATE)
    with pytest.raises(InvalidTransition):
        absence.complete(now=IN_RANGE, today=IN_RANGE_DATE)
    absence.complete(now=AFTER, today=AFTER_DATE)


def test_coverage_alert_emits_a_second_event() -> None:
    absence = make_absence(coverage_alert=True)
    events = absence.pull_events()
    assert [event.event_type for event in events] == [
        "absence.planned",
        "absence.coverage_alert_raised",
    ]
    assert events[0].payload["coverage_alert"] is True
    assert events[1].payload["starts_on"] == "2026-07-20"


def test_naive_event_instant_is_rejected() -> None:
    with pytest.raises(InvariantViolation):
        make_absence(now=datetime(2026, 6, 15, 9, 0))


def test_reconstitute_preserves_state_without_events() -> None:
    absence = make_absence()
    restored = Absence.reconstitute(
        id=absence.id,
        version=absence.version,
        organization_id=absence.organization_id,
        employee_id=absence.employee_id,
        absence_type_id=absence.absence_type_id,
        status=absence.status,
        starts_on=absence.starts_on,
        ends_on=absence.ends_on,
        unit=absence.unit,
        days_count=absence.days_count,
    )
    assert restored.status is AbsenceStatus.PLANNED
    assert not restored.has_events


def test_active_absence_can_be_cancelled_but_cancelled_is_terminal() -> None:
    absence = make_absence()
    absence.activate(now=IN_RANGE, today=IN_RANGE_DATE)
    absence.cancel(now=IN_RANGE, reason="early_return")
    assert absence.status is AbsenceStatus.CANCELLED
    with pytest.raises(InvalidTransition):
        absence.activate(now=IN_RANGE, today=IN_RANGE_DATE)
    with pytest.raises(InvalidTransition):
        absence.complete(now=AFTER, today=AFTER_DATE)


def test_business_local_midnight_is_not_the_utc_date() -> None:
    absence = make_absence()
    utc_instant = datetime(2026, 7, 19, 21, 30, tzinfo=UTC)  # 2026-07-20 00:30 EEST
    absence.activate(now=utc_instant, today=date(2026, 7, 20))
    assert absence.status is AbsenceStatus.ACTIVE


def test_active_cancel_requires_a_reason() -> None:
    absence = make_absence()
    absence.activate(now=IN_RANGE, today=IN_RANGE_DATE)
    with pytest.raises(InvariantViolation):
        absence.cancel(now=IN_RANGE)
    absence.cancel(now=IN_RANGE, reason="early_return")
    event = absence.pull_events()[-1]
    assert event.payload["reason"] == "early_return"
    assert event.payload["request_id"] is None
