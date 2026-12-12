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
    absence.activate(now=NOW)
    assert absence.status is AbsenceStatus.ACTIVE
    assert absence.version == 2
    assert [event.event_type for event in absence.pull_events()] == ["absence.activated"]

    absence.complete(now=NOW)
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
    absence.activate(now=NOW)
    absence.complete(now=NOW)
    with pytest.raises(InvalidTransition):
        absence.cancel(now=NOW)
    with pytest.raises(InvalidTransition):
        absence.activate(now=NOW)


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
