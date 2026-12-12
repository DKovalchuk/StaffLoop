"""AC-13 holiday calendar: computed Orthodox Easter, holidays, hram and transfers."""

from __future__ import annotations

from datetime import date
from uuid import UUID

import pytest

from staffloop.domain.availability.calendar import (
    HolidayCalendar,
    Transfer,
    monday_after_easter,
    orthodox_easter,
)
from staffloop.domain.availability.schedule import WorkSchedule
from staffloop.domain.shared.errors import InvariantViolation
from staffloop.domain.shared.value_objects import DateRange

pytestmark = pytest.mark.unit

CALENDAR_ID = UUID("09000000-0000-4000-8000-000000000001")


def _calendar(
    *,
    fixed_dates: frozenset[date] | None = None,
    transfers: tuple[Transfer, ...] = (),
    hram: date | None = None,
    working_day_overrides: frozenset[date] = frozenset(),
    is_partial: bool = True,
) -> HolidayCalendar:
    return HolidayCalendar(
        id=CALENDAR_ID,
        country_code="MD",
        year=2026,
        version="md-2026.1",
        fixed_dates=frozenset({date(2026, 1, 1)}) if fixed_dates is None else fixed_dates,
        transfers=transfers,
        hram=hram,
        working_day_overrides=working_day_overrides,
        is_partial=is_partial,
    )


@pytest.mark.parametrize(
    ("year", "expected"),
    [
        (2024, date(2024, 5, 5)),
        (2025, date(2025, 4, 20)),
        (2026, date(2026, 4, 12)),
        (2027, date(2027, 5, 2)),
        (2028, date(2028, 4, 16)),
    ],
)
def test_orthodox_easter_matches_the_golden_vectors(year: int, expected: date) -> None:
    assert orthodox_easter(year) == expected


@pytest.mark.parametrize(
    ("year", "expected"),
    [
        (2024, date(2024, 5, 13)),
        (2025, date(2025, 4, 28)),
        (2026, date(2026, 4, 20)),
        (2027, date(2027, 5, 10)),
        (2028, date(2028, 4, 24)),
    ],
)
def test_monday_after_easter_matches_the_golden_vectors(year: int, expected: date) -> None:
    assert monday_after_easter(year) == expected


@pytest.mark.parametrize("year", [1899, 2100])
def test_easter_rejects_years_outside_the_supported_julian_offset(year: int) -> None:
    with pytest.raises(InvariantViolation) as raised:
        orthodox_easter(year)
    assert raised.value.code == "calendar.easter.unsupported"


def test_w2_partial_calendar_has_thirteen_distinct_public_holidays(
    w2_calendar: HolidayCalendar,
) -> None:
    holidays = w2_calendar.holiday_dates(DateRange(date(2026, 1, 1), date(2026, 12, 31)))

    assert len(holidays) == 13
    assert holidays == tuple(sorted(set(holidays)))
    assert date(2026, 4, 12) in holidays
    assert date(2026, 4, 13) in holidays
    assert date(2026, 4, 20) in holidays
    assert date(2026, 5, 9) in holidays


def test_computed_easter_days_are_non_working_but_ordinary_weekends_are_not_holidays(
    w2_calendar: HolidayCalendar,
) -> None:
    assert w2_calendar.easter == date(2026, 4, 12)
    assert w2_calendar.monday_after_easter == date(2026, 4, 20)

    assert w2_calendar.is_non_working(date(2026, 4, 12))
    assert w2_calendar.is_non_working(date(2026, 4, 13))
    assert w2_calendar.is_non_working(date(2026, 4, 20))
    assert not w2_calendar.is_non_working(date(2026, 4, 14))
    assert not w2_calendar.is_non_working(date(2026, 4, 19))
    assert not w2_calendar.is_non_working(date(2026, 4, 21))


def test_transfers_remove_the_source_holiday_and_add_the_target() -> None:
    calendar = _calendar(
        fixed_dates=frozenset({date(2026, 3, 8), date(2026, 5, 9)}),
        transfers=(
            Transfer(moved_from=date(2026, 3, 8), moved_to=date(2026, 3, 9)),
            Transfer(moved_from=date(2026, 5, 9), moved_to=date(2026, 5, 11)),
        ),
    )

    assert not calendar.is_non_working(date(2026, 3, 8))
    assert calendar.is_non_working(date(2026, 3, 9))
    assert not calendar.is_non_working(date(2026, 5, 9))
    assert calendar.is_non_working(date(2026, 5, 11))


def test_a_transferred_holiday_cannot_also_be_a_working_override() -> None:
    with pytest.raises(InvariantViolation) as raised:
        _calendar(
            transfers=(Transfer(moved_from=date(2026, 5, 9), moved_to=date(2026, 5, 11)),),
            working_day_overrides=frozenset({date(2026, 5, 11)}),
        )
    assert raised.value.code == "calendar.conflict"


def test_a_working_day_override_turns_a_weekend_into_a_working_day(
    std_schedule: WorkSchedule,
) -> None:
    calendar = _calendar(working_day_overrides=frozenset({date(2026, 5, 16)}))

    assert calendar.is_working_day(date(2026, 5, 16), std_schedule)
    assert not calendar.is_working_day(date(2026, 5, 17), std_schedule)


def test_a_configured_hram_is_non_working_and_not_a_regular_weekday(
    std_schedule: WorkSchedule,
) -> None:
    calendar = _calendar(hram=date(2026, 5, 14))

    assert calendar.is_non_working(date(2026, 5, 14))
    assert not calendar.is_non_working(date(2026, 5, 15))
    assert not calendar.is_working_day(date(2026, 5, 14), std_schedule)
    assert date(2026, 5, 14) in calendar.holiday_dates(
        DateRange(date(2026, 5, 11), date(2026, 5, 17))
    )


def test_holiday_dates_are_sorted_and_limited_to_the_requested_range(
    w2_calendar: HolidayCalendar,
) -> None:
    holidays = w2_calendar.holiday_dates(DateRange(date(2026, 4, 6), date(2026, 4, 19)))

    assert holidays == (date(2026, 4, 12), date(2026, 4, 13))


def test_calendar_rejects_a_fixed_holiday_outside_its_year() -> None:
    with pytest.raises(InvariantViolation) as raised:
        _calendar(fixed_dates=frozenset({date(2027, 1, 1)}))
    assert raised.value.code == "calendar.date.out_of_year"


def test_calendar_rejects_an_invalid_country_code_and_year() -> None:
    with pytest.raises(InvariantViolation) as country:
        HolidayCalendar(
            id=CALENDAR_ID,
            country_code="Moldova",
            year=2026,
            version="md-2026.1",
            fixed_dates=frozenset(),
        )
    assert country.value.code == "calendar.country.invalid"

    with pytest.raises(InvariantViolation) as year:
        HolidayCalendar(
            id=CALENDAR_ID,
            country_code="MD",
            year=1999,
            version="md-1999.1",
            fixed_dates=frozenset(),
        )
    assert year.value.code == "calendar.year.invalid"


def test_calendar_rejects_an_empty_version() -> None:
    with pytest.raises(InvariantViolation) as raised:
        HolidayCalendar(
            id=CALENDAR_ID,
            country_code="MD",
            year=2026,
            version=" ",
            fixed_dates=frozenset(),
        )
    assert raised.value.code == "calendar.version.invalid"
