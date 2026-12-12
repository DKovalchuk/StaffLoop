"""Shared alternatives fixture: the SPEC/14 §9.9 independent unit vector."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from uuid import UUID

from staffloop.domain.absences.absence import AbsenceStatus
from staffloop.domain.absences.absence_type import AbsenceCode, AbsenceUnit
from staffloop.domain.availability.alternatives import (
    AlternativeContext,
    AlternativeOptions,
    AlternativeRequest,
)
from staffloop.domain.availability.calendar import HolidayCalendar
from staffloop.domain.availability.coverage import (
    CoverageAppliesOn,
    CoverageEmployee,
    CoverageEmployeeStatus,
    CoverageRequirement,
)
from staffloop.domain.availability.intervals import AbsenceInterval
from staffloop.domain.availability.schedule import ScheduleKind, WorkSchedule
from staffloop.domain.shared.value_objects import DateRange

UNIT_ID = UUID("02000000-0000-4000-8000-0000000000c1")
CALENDAR_ID = UUID("09000000-0000-4000-8000-000000000026")
E1 = UUID("06000000-0000-4000-8000-0000000000e1")
E2 = UUID("06000000-0000-4000-8000-0000000000e2")
E3 = UUID("06000000-0000-4000-8000-0000000000e3")
E4 = UUID("06000000-0000-4000-8000-0000000000e4")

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


def calendar_2026() -> HolidayCalendar:
    return HolidayCalendar(
        id=CALENDAR_ID,
        country_code="MD",
        year=2026,
        version="2026.1",
        fixed_dates=W2_HOLIDAYS,
    )


def weekly_schedule(
    identifier: str, *, workdays: tuple[int, ...] = (1, 2, 3, 4, 5)
) -> WorkSchedule:
    return WorkSchedule(
        id=UUID(f"08000000-0000-4000-8000-{identifier:0>12}"),
        code=f"SCH-{identifier}",
        kind=ScheduleKind.WEEKLY,
        timezone="Europe/Chisinau",
        effective_from=date(2026, 1, 1),
        effective_to=None,
        weekly_hours=Decimal("40"),
        daily_hours=Decimal("8"),
        workdays=workdays,
        fte=Decimal("1"),
    )


def hourly_part_time_schedule() -> WorkSchedule:
    return WorkSchedule(
        id=UUID("08000000-0000-4000-8000-00000000e300"),
        code="SCH-E3-0.5",
        kind=ScheduleKind.HOURLY,
        timezone="Europe/Chisinau",
        effective_from=date(2026, 1, 1),
        effective_to=None,
        weekly_hours=Decimal("20"),
        daily_hours=Decimal("4"),
        workdays=(1, 2, 3, 4, 5),
        fte=Decimal("0.5"),
    )


def coverage_employees() -> tuple[CoverageEmployee, ...]:
    weekly = weekly_schedule("e1")
    weekly_two = weekly_schedule("e2")
    weekly_four = weekly_schedule("e4")
    return tuple(
        CoverageEmployee(
            id=employee_id,
            org_unit_path=(UNIT_ID,),
            role="coordinator",
            status=CoverageEmployeeStatus.ACTIVE,
            contract_starts_on=date(2026, 1, 1),
            contract_ends_on=None,
            last_working_day=None,
            schedule=schedule,
        )
        for employee_id, schedule in (
            (E1, weekly),
            (E2, weekly_two),
            (E3, hourly_part_time_schedule()),
            (E4, weekly_four),
        )
    )


def coverage_requirement() -> CoverageRequirement:
    return CoverageRequirement(
        id=UUID("0d000000-0000-4000-8000-0000000000c1"),
        org_unit_id=UNIT_ID,
        role=None,
        required_staff=2,
        required_fte=Decimal("2.0"),
        applies_on=CoverageAppliesOn.WORKING_DAYS,
        effective_from=date(2026, 1, 1),
    )


def existing_absences() -> tuple[AbsenceInterval, ...]:
    return (
        AbsenceInterval(
            id=UUID("16000000-0000-4000-8000-0000000000e2"),
            employee_id=E2,
            absence_type=AbsenceCode.ANNUAL,
            period=DateRange(date(2026, 3, 18), date(2026, 3, 20)),
            unit=AbsenceUnit.CALENDAR_DAYS,
            status=AbsenceStatus.PLANNED,
        ),
        AbsenceInterval(
            id=UUID("16000000-0000-4000-8000-0000000000e4"),
            employee_id=E4,
            absence_type=AbsenceCode.ANNUAL,
            period=DateRange(date(2026, 3, 16), date(2026, 3, 17)),
            unit=AbsenceUnit.CALENDAR_DAYS,
            status=AbsenceStatus.PLANNED,
        ),
    )


def alternatives_context(
    *,
    today: date = date(2026, 3, 16),
    charged_amount: Decimal = Decimal("3"),
    balance_available: Decimal | None = Decimal("28"),
    notice_days: int = 0,
    search_days: int = 90,
    max_results: int = 3,
    first_year_eligible: bool = True,
    split_plan_valid: bool = True,
) -> AlternativeContext:
    return AlternativeContext(
        request=AlternativeRequest(
            employee_id=E1,
            absence_type=AbsenceCode.ANNUAL,
            starts_on=date(2026, 3, 16),
            ends_on=date(2026, 3, 18),
            charged_unit=AbsenceUnit.CALENDAR_DAYS,
            charged_amount=charged_amount,
            balance_available=balance_available,
        ),
        schedule=weekly_schedule("e1"),
        calendar=calendar_2026(),
        options=AlternativeOptions(
            today=today,
            search_days=search_days,
            max_results=max_results,
        ),
        coverage_requirements=(coverage_requirement(),),
        coverage_employees=coverage_employees(),
        existing_absences=existing_absences(),
        unit_path=(UNIT_ID,),
        notice_days=notice_days,
        first_year_eligible=first_year_eligible,
        split_plan_valid=split_plan_valid,
        reason_code="COVERAGE_CONFLICT",
    )
