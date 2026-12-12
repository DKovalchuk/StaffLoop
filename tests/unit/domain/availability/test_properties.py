"""Boundary and property-based invariants for date-only availability arithmetic."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
from uuid import UUID

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from staffloop.domain.absences.absence_type import AbsenceUnit
from staffloop.domain.availability.calendar import HolidayCalendar, orthodox_easter
from staffloop.domain.availability.duration import calculate_duration
from staffloop.domain.availability.schedule import ScheduleKind, WorkSchedule
from staffloop.domain.shared.value_objects import DateRange

pytestmark = pytest.mark.unit

CALENDAR_ID = UUID("09000000-0000-4000-8000-000000000001")


def _schedule() -> WorkSchedule:
    return WorkSchedule(
        id=UUID("08000000-0000-4000-8000-000000000001"),
        code="SCH-STD-5-2",
        kind=ScheduleKind.WEEKLY,
        timezone="Europe/Chisinau",
        effective_from=date(2026, 1, 1),
        effective_to=None,
        weekly_hours=Decimal("40"),
        daily_hours=Decimal("8"),
        workdays=(1, 2, 3, 4, 5),
        break_minutes=60,
        fte=Decimal("1"),
    )


def _calendar(year: int) -> HolidayCalendar:
    return HolidayCalendar(
        id=CALENDAR_ID,
        country_code="MD",
        year=year,
        version=f"test-{year}",
        fixed_dates=frozenset(),
    )


def test_leap_day_is_counted_once_in_a_range(
    std_schedule: WorkSchedule,
) -> None:
    calendar = _calendar(2028)

    duration = calculate_duration(
        DateRange(date(2028, 2, 28), date(2028, 3, 1)),
        AbsenceUnit.CALENDAR_DAYS,
        std_schedule,
        calendar,
    )

    assert list(DateRange(date(2028, 2, 28), date(2028, 3, 1))) == [
        date(2028, 2, 28),
        date(2028, 2, 29),
        date(2028, 3, 1),
    ]
    assert duration.calendar_days == 3
    assert duration.charged_amount == Decimal("3")
    assert duration.working_days == 3


@settings(max_examples=60, derandomize=True)
@given(
    start=st.dates(min_value=date(2026, 1, 1), max_value=date(2026, 12, 1)),
    span=st.integers(min_value=0, max_value=30),
)
def test_charged_calendar_days_are_within_the_inclusive_range(start: date, span: int) -> None:
    calendar = _calendar(2026)
    period = DateRange(start, start + timedelta(days=span))
    duration = calculate_duration(
        period,
        AbsenceUnit.CALENDAR_DAYS,
        _schedule(),
        calendar,
    )
    easter = orthodox_easter(2026)
    holidays = {easter, easter + timedelta(days=1), easter + timedelta(days=8)}
    independent_charge = sum(1 for day in period if day not in holidays)

    assert duration.calendar_days == span + 1
    assert duration.charged_amount == Decimal(independent_charge)
    assert Decimal("0") <= duration.charged_amount <= Decimal(duration.calendar_days)
    assert duration.holiday_dates == tuple(sorted(set(duration.holiday_dates)))


@settings(max_examples=60, derandomize=True)
@given(
    start=st.dates(min_value=date(2026, 1, 1), max_value=date(2026, 12, 1)),
    span=st.integers(min_value=0, max_value=30),
    offset=st.integers(min_value=-30, max_value=30),
)
def test_date_range_overlap_is_symmetric_and_inclusive(start: date, span: int, offset: int) -> None:
    first = DateRange(start, start + timedelta(days=span))
    second = DateRange(start + timedelta(days=offset), start + timedelta(days=offset + span))

    disjoint = first.ends_on < second.starts_on or second.ends_on < first.starts_on
    adjacent = DateRange(first.ends_on + timedelta(days=1), first.ends_on + timedelta(days=1))

    assert first.overlaps(second) == (not disjoint)
    assert first.overlaps(second) is second.overlaps(first)
    assert not first.overlaps(adjacent)
    assert first.contains(start)
    assert first.contains(first.ends_on)
    assert not first.contains(first.starts_on - timedelta(days=1))
    assert not first.contains(first.ends_on + timedelta(days=1))
