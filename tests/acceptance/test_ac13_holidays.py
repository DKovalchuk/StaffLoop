"""AC-13 acceptance: holidays, computed Easter, hram and rest-day transfers.

The API scenarios bind the AC-13 Gherkin to the request boundary (T16b): holidays, Easter,
local hram and a transferred working Saturday are asserted from the submitted request and its
trace. Pure calendar/schedule assertions remain at the availability-engine boundary.
"""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
from uuid import UUID

import pytest

from staffloop.domain.absences.absence_type import AbsenceUnit
from staffloop.domain.availability.calendar import HolidayCalendar, Transfer
from staffloop.domain.availability.coverage import (
    CoverageEmployee,
    CoverageEmployeeStatus,
    CoverageRequirement,
    compute_coverage,
)
from staffloop.domain.availability.duration import calculate_duration
from staffloop.domain.availability.schedule import ScheduleKind, WorkSchedule
from staffloop.domain.shared.value_objects import DateRange
from tests.acceptance.request_api import (
    EARLY,
    EMPLOYEE,
    annual_balance,
    client_for,
    login,
    read_trace,
    set_annual_employee,
    submit,
)
from tests.integration.support import MigratedDb

pytestmark = pytest.mark.acceptance

CALENDAR_ID = UUID("09000000-0000-4000-8000-000000000001")
SCHEDULE_ID = UUID("08000000-0000-4000-8000-000000000001")
W2_HOLIDAYS = frozenset(
    {
        date(2026, 1, 1),
        date(2026, 1, 7),
        date(2026, 1, 8),
        date(2026, 3, 8),
        date(2026, 5, 1),
        date(2026, 5, 9),
        date(2026, 6, 1),
        date(2026, 8, 27),
        date(2026, 8, 31),
        date(2026, 12, 25),
    }
)


def _schedule() -> WorkSchedule:
    return WorkSchedule(
        id=SCHEDULE_ID,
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


def _calendar(
    *,
    fixed_dates: frozenset[date] = W2_HOLIDAYS,
    transfers: tuple[Transfer, ...] = (),
    hram: date | None = None,
    working_day_overrides: frozenset[date] = frozenset(),
) -> HolidayCalendar:
    return HolidayCalendar(
        id=CALENDAR_ID,
        country_code="MD",
        year=2026,
        version="md-2026.1",
        fixed_dates=fixed_dates,
        transfers=transfers,
        hram=hram,
        working_day_overrides=working_day_overrides,
        is_partial=True,
    )


def test_ac13_annual_leave_is_charged_in_calendar_days_including_weekends() -> None:
    calendar = _calendar()

    duration = calculate_duration(
        DateRange(date(2026, 3, 13), date(2026, 3, 16)),
        AbsenceUnit.CALENDAR_DAYS,
        _schedule(),
        calendar,
    )

    assert duration.charged_amount == Decimal("4")
    assert duration.holiday_dates == ()


def test_ac13_non_working_holidays_are_excluded_from_the_charge() -> None:
    calendar = _calendar()
    period = DateRange(date(2026, 4, 10), date(2026, 4, 14))

    duration = calculate_duration(period, AbsenceUnit.CALENDAR_DAYS, _schedule(), calendar)

    assert duration.charged_amount == Decimal("3")
    assert date(2026, 4, 12) in duration.holiday_dates
    assert date(2026, 4, 13) in duration.holiday_dates
    assert len(set(duration.holiday_dates)) == len(duration.holiday_dates)


def test_ac13_orthodox_easter_dates_are_computed_for_2026() -> None:
    calendar = _calendar()

    assert calendar.easter == date(2026, 4, 12)
    assert calendar.easter + timedelta(days=1) == date(2026, 4, 13)
    assert calendar.is_non_working(date(2026, 4, 13))
    assert calendar.monday_after_easter == date(2026, 4, 20)
    assert calendar.is_non_working(date(2026, 4, 20))


def test_ac13_a_range_that_starts_on_a_holiday_does_not_charge_the_holiday() -> None:
    calendar = _calendar()

    duration = calculate_duration(
        DateRange(date(2026, 1, 7), date(2026, 1, 9)),
        AbsenceUnit.CALENDAR_DAYS,
        _schedule(),
        calendar,
    )

    assert duration.charged_amount == Decimal("1")
    assert date(2026, 1, 7) in duration.holiday_dates
    assert date(2026, 1, 8) in duration.holiday_dates
    assert date(2026, 1, 9) not in duration.holiday_dates


def test_ac13_a_configured_local_hram_is_not_charged_as_annual_leave() -> None:
    hram = date(2026, 5, 14)
    calendar = _calendar(hram=hram)

    duration = calculate_duration(
        DateRange(date(2026, 5, 13), date(2026, 5, 15)),
        AbsenceUnit.CALENDAR_DAYS,
        _schedule(),
        calendar,
    )

    assert calendar.is_non_working(hram)
    assert duration.charged_amount == Decimal("2")
    assert hram in duration.holiday_dates


def test_ac13_a_transferred_saturday_counts_as_a_working_day() -> None:
    saturday = date(2026, 5, 16)
    calendar = _calendar(
        transfers=(Transfer(moved_from=date(2026, 5, 9), moved_to=date(2026, 5, 11)),),
        working_day_overrides=frozenset({saturday}),
    )

    assert calendar.is_working_day(saturday, _schedule())
    duration = calculate_duration(
        DateRange(date(2026, 5, 11), date(2026, 5, 16)),
        AbsenceUnit.WORKING_DAYS,
        _schedule(),
        calendar,
    )

    assert duration.charged_amount == Decimal("5")
    assert duration.working_days == 5


def test_ac13_a_transferred_saturday_counts_for_coverage() -> None:
    saturday = date(2026, 5, 16)
    employee = CoverageEmployee(
        id=UUID("00000000-0000-4000-8000-000000000005"),
        org_unit_path=(UUID("01000000-0000-4000-8000-000000000001"),),
        role=None,
        status=CoverageEmployeeStatus.ACTIVE,
        contract_starts_on=date(2020, 1, 20),
        contract_ends_on=None,
        last_working_day=None,
        schedule=_schedule(),
    )
    requirement = CoverageRequirement(
        id=UUID("0d000000-0000-4000-8000-000000000001"),
        org_unit_id=UUID("01000000-0000-4000-8000-000000000001"),
        role=None,
        required_staff=1,
        effective_from=date(2026, 1, 1),
    )
    calendar = _calendar(working_day_overrides=frozenset({saturday}))

    result = compute_coverage(
        period=DateRange(saturday, saturday),
        requirements=(requirement,),
        employees=(employee,),
        absences=(),
        calendar=calendar,
    )

    assert result.checks[0].required is True
    assert result.checks[0].present_staff == 1
    assert result.ok is True


def test_ac13_holidays_are_excluded_from_the_api_charge(seeded: MigratedDb) -> None:
    before = annual_balance(seeded)
    with client_for(seeded, now=EARLY) as client:
        csrf = login(client, EMPLOYEE)
        response = submit(client, csrf, "ac13-easter-0001", "2026-04-10", "2026-04-14")

        assert response.status_code == 201, response.text
        body = response.json()
        assert body["request"]["status"] == "auto_approved"
        assert body["request"]["days_count"] == 3.0
        trace = read_trace(client, body["request"]["id"])
        assert trace["facts"]["request.calendar_days"] == "5"
        assert trace["facts"]["request.charged_amount"] == "3"
        assert trace["facts"]["calendar.holiday_dates"] == ["2026-04-12", "2026-04-13"]

    assert annual_balance(seeded)[1] == before[1] + 3


def test_ac13_a_range_starting_on_a_holiday_is_charged_at_the_api(seeded: MigratedDb) -> None:
    with client_for(seeded) as client:
        csrf = login(client, EMPLOYEE)
        response = submit(client, csrf, "ac13-holiday-start-0001", "2026-08-27", "2026-08-29")

        assert response.status_code == 201, response.text
        body = response.json()
        assert body["request"]["status"] == "auto_approved"
        assert body["request"]["days_count"] == 2.0
        trace = read_trace(client, body["request"]["id"])
        assert trace["facts"]["calendar.holiday_dates"] == ["2026-08-27"]
        assert trace["facts"]["request.charged_amount"] == "2"


def test_ac13_hram_and_a_transferred_saturday_are_reflected_at_the_api(
    seeded: MigratedDb, monkeypatch: pytest.MonkeyPatch
) -> None:
    hram = date(2026, 5, 14)
    calendar = HolidayCalendar(
        id=CALENDAR_ID,
        country_code="MD",
        year=2026,
        version="test-2026",
        fixed_dates=frozenset(),
        transfers=(),
        hram=hram,
        working_day_overrides=frozenset({date(2026, 5, 16)}),
        is_partial=True,
    )
    monkeypatch.setattr(
        "staffloop.infrastructure.db.repositories.requests_read.load_calendar",
        lambda year: calendar,
    )
    # Employee 5 has a weekly schedule and no split-rule pressure after the ledger reset.
    set_annual_employee(seeded, hire_date=date(2020, 1, 20), employee=5)

    with client_for(seeded, now=EARLY) as client:
        csrf = login(client, 5)
        response = submit(client, csrf, "ac13-hram-0001", "2026-05-11", "2026-05-25")

        assert response.status_code == 201, response.text
        body = response.json()
        assert body["request"]["status"] == "pending_manager"
        assert body["request"]["days_count"] == 14.0
        trace = read_trace(client, body["request"]["id"])
        assert trace["facts"]["request.calendar_days"] == "15"
        assert trace["facts"]["request.charged_amount"] == "14"
        assert trace["facts"]["request.working_days"] == "11"
        assert trace["facts"]["calendar.holiday_dates"] == ["2026-05-14"]
