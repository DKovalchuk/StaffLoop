"""Charged duration: calendar days, working days and hours (SPEC/14 §5.4, §13.2)."""

from __future__ import annotations

from dataclasses import replace
from datetime import date
from decimal import Decimal

import pytest

from staffloop.domain.absences.absence_type import AbsenceUnit
from staffloop.domain.availability.calendar import HolidayCalendar, Transfer
from staffloop.domain.availability.duration import ChargedDuration, calculate_duration
from staffloop.domain.availability.schedule import WorkSchedule
from staffloop.domain.shared.errors import InvariantViolation
from staffloop.domain.shared.value_objects import DateRange

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    ("start", "end", "calendar_days", "working_days", "charged"),
    [
        (date(2026, 1, 1), date(2026, 1, 31), 31, 19, 28),
        (date(2026, 4, 6), date(2026, 4, 19), 14, 9, 12),
        (date(2026, 5, 7), date(2026, 5, 15), 9, 7, 8),
        (date(2026, 3, 7), date(2026, 3, 9), 3, 1, 2),
        (date(2026, 4, 20), date(2026, 4, 24), 5, 4, 4),
    ],
)
def test_calendar_day_charge_matches_the_golden_vectors(
    w2_calendar: HolidayCalendar,
    std_schedule: WorkSchedule,
    start: date,
    end: date,
    calendar_days: int,
    working_days: int,
    charged: int,
) -> None:
    duration = calculate_duration(
        DateRange(start, end), AbsenceUnit.CALENDAR_DAYS, std_schedule, w2_calendar
    )

    assert duration.calendar_days == calendar_days
    assert duration.working_days == working_days
    assert duration.charged_amount == Decimal(charged)
    assert duration.unit is AbsenceUnit.CALENDAR_DAYS


@pytest.mark.parametrize(
    ("start", "end", "working_days"),
    [
        (date(2026, 1, 1), date(2026, 1, 31), 19),
        (date(2026, 4, 6), date(2026, 4, 19), 9),
        (date(2026, 5, 7), date(2026, 5, 15), 7),
        (date(2026, 3, 7), date(2026, 3, 9), 1),
        (date(2026, 4, 20), date(2026, 4, 24), 4),
    ],
)
def test_working_day_charge_uses_the_schedule_and_calendar(
    w2_calendar: HolidayCalendar,
    std_schedule: WorkSchedule,
    start: date,
    end: date,
    working_days: int,
) -> None:
    duration = calculate_duration(
        DateRange(start, end), AbsenceUnit.WORKING_DAYS, std_schedule, w2_calendar
    )

    assert duration.charged_amount == Decimal(working_days)


@pytest.mark.parametrize(
    ("schedule", "start", "end", "expected_hours"),
    [
        ("std_schedule", date(2026, 1, 1), date(2026, 1, 31), Decimal("152")),
        ("hourly_schedule", date(2026, 1, 1), date(2026, 1, 31), Decimal("76")),
        # January has 16 rotation on-duty days, but 1 January is a public holiday and is not
        # chargeable as leave (SPEC/14 §5.4, §12.3): 15 x 12 h = 180 h.
        ("rotation_schedule", date(2026, 1, 1), date(2026, 1, 31), Decimal("180")),
        ("rotation_schedule", date(2026, 3, 16), date(2026, 3, 22), Decimal("36")),
    ],
)
def test_hour_charge_sums_scheduled_hours_on_working_days(
    schedule: str,
    start: date,
    end: date,
    expected_hours: Decimal,
    request: pytest.FixtureRequest,
    w2_calendar: HolidayCalendar,
) -> None:
    work_schedule = request.getfixturevalue(schedule)

    duration = calculate_duration(
        DateRange(start, end), AbsenceUnit.HOURS, work_schedule, w2_calendar
    )

    assert duration.charged_amount == expected_hours
    assert duration.hours == expected_hours


def test_half_fte_full_day_time_off_is_four_hours(
    hourly_schedule: WorkSchedule, w2_calendar: HolidayCalendar
) -> None:
    duration = calculate_duration(
        DateRange(date(2026, 1, 5), date(2026, 1, 5)),
        AbsenceUnit.HOURS,
        hourly_schedule,
        w2_calendar,
    )

    assert duration.charged_amount == Decimal("4")


def test_duration_reports_holiday_dates_sorted(
    std_schedule: WorkSchedule, w2_calendar: HolidayCalendar
) -> None:
    duration = calculate_duration(
        DateRange(date(2026, 4, 6), date(2026, 4, 19)),
        AbsenceUnit.CALENDAR_DAYS,
        std_schedule,
        w2_calendar,
    )

    assert duration.holiday_dates == (date(2026, 4, 12), date(2026, 4, 13))


def test_a_range_with_no_working_day_has_zero_charge(
    std_schedule: WorkSchedule, w2_calendar: HolidayCalendar
) -> None:
    weekend = calculate_duration(
        DateRange(date(2026, 3, 7), date(2026, 3, 8)),
        AbsenceUnit.WORKING_DAYS,
        std_schedule,
        w2_calendar,
    )
    hours = calculate_duration(
        DateRange(date(2026, 3, 7), date(2026, 3, 8)),
        AbsenceUnit.HOURS,
        std_schedule,
        w2_calendar,
    )

    assert weekend.charged_amount == Decimal("0")
    assert hours.charged_amount == Decimal("0")


def test_an_unknown_unit_is_rejected(
    std_schedule: WorkSchedule, w2_calendar: HolidayCalendar
) -> None:
    with pytest.raises(InvariantViolation) as raised:
        calculate_duration(
            DateRange(date(2026, 3, 16), date(2026, 3, 18)),
            "weeks",  # type: ignore[arg-type]
            std_schedule,
            w2_calendar,
        )
    assert raised.value.code == "duration.unit.invalid"


def test_duration_is_a_frozen_value() -> None:
    duration = ChargedDuration(
        unit=AbsenceUnit.CALENDAR_DAYS,
        calendar_days=3,
        working_days=3,
        hours=Decimal("24"),
        charged_amount=Decimal("3"),
        holiday_dates=(),
    )

    with pytest.raises(AttributeError):
        duration.charged_amount = Decimal("4")  # type: ignore[misc]


def test_transfer_fixture_matches_the_corrected_section_13_3_vector(
    w2_calendar: HolidayCalendar, std_schedule: WorkSchedule
) -> None:
    # SPEC/14 §5.3: the source stops being a non-working holiday and the target becomes one.
    calendar = replace(
        w2_calendar,
        transfers=(
            Transfer(moved_from=date(2026, 3, 8), moved_to=date(2026, 3, 9)),
            Transfer(moved_from=date(2026, 5, 9), moved_to=date(2026, 5, 11)),
        ),
        version="CAL-TRANSFER-TEST",
    )

    march = calculate_duration(
        DateRange(date(2026, 3, 7), date(2026, 3, 9)),
        AbsenceUnit.CALENDAR_DAYS,
        std_schedule,
        calendar,
    )
    may = calculate_duration(
        DateRange(date(2026, 5, 7), date(2026, 5, 15)),
        AbsenceUnit.CALENDAR_DAYS,
        std_schedule,
        calendar,
    )
    may_hours = calculate_duration(
        DateRange(date(2026, 5, 7), date(2026, 5, 15)),
        AbsenceUnit.HOURS,
        std_schedule,
        calendar,
    )

    assert (march.charged_amount, march.working_days) == (Decimal("2"), 0)
    assert (may.charged_amount, may.working_days) == (Decimal("8"), 6)
    assert may_hours.charged_amount == Decimal("48")


def test_a_schedule_must_cover_the_whole_range(
    std_schedule: WorkSchedule, w2_calendar: HolidayCalendar
) -> None:
    short = replace(std_schedule, effective_to=date(2026, 7, 1))

    with pytest.raises(InvariantViolation) as raised:
        calculate_duration(
            DateRange(date(2026, 12, 1), date(2026, 12, 2)),
            AbsenceUnit.CALENDAR_DAYS,
            short,
            w2_calendar,
        )
    assert raised.value.code == "schedule.not_effective"


def test_a_cross_year_range_is_rejected_until_split_by_year(
    std_schedule: WorkSchedule, w2_calendar: HolidayCalendar
) -> None:
    with pytest.raises(InvariantViolation) as raised:
        calculate_duration(
            DateRange(date(2026, 12, 24), date(2027, 1, 2)),
            AbsenceUnit.CALENDAR_DAYS,
            std_schedule,
            w2_calendar,
        )
    assert raised.value.code == "calendar.scope.invalid"


def test_rotation_january_charge_excludes_the_new_year_holiday(
    rotation_schedule: WorkSchedule, w2_calendar: HolidayCalendar
) -> None:
    duration = calculate_duration(
        DateRange(date(2026, 1, 1), date(2026, 1, 31)),
        AbsenceUnit.HOURS,
        rotation_schedule,
        w2_calendar,
    )

    assert duration.working_days == 15
    assert duration.charged_amount == Decimal("180")


def test_a_working_override_saturday_supplies_eight_paid_hours(
    std_schedule: WorkSchedule, w2_calendar: HolidayCalendar
) -> None:
    saturday = date(2026, 5, 16)
    calendar = replace(w2_calendar, working_day_overrides=frozenset({saturday}))

    duration = calculate_duration(
        DateRange(saturday, saturday),
        AbsenceUnit.HOURS,
        std_schedule,
        calendar,
    )

    assert duration.working_days == 1
    assert duration.hours == Decimal("8")
    assert duration.charged_amount == Decimal("8")
