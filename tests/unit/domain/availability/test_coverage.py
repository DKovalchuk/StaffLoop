"""Coverage computation: subtree population, presence, FTE and requirements (SPEC/14 §7)."""

from __future__ import annotations

from dataclasses import replace
from datetime import date
from decimal import Decimal
from uuid import UUID

import pytest

from staffloop.domain.absences.absence import AbsenceStatus
from staffloop.domain.absences.absence_type import AbsenceCode, AbsenceUnit
from staffloop.domain.availability.calendar import HolidayCalendar
from staffloop.domain.availability.coverage import (
    CoverageAppliesOn,
    CoverageEmployee,
    CoverageEmployeeStatus,
    CoverageRequirement,
    CoverageSeverity,
    ProjectedAbsence,
    compute_coverage,
)
from staffloop.domain.availability.intervals import AbsenceInterval
from staffloop.domain.availability.schedule import WorkSchedule
from staffloop.domain.shared.errors import InvariantViolation
from staffloop.domain.shared.value_objects import DateRange

pytestmark = pytest.mark.unit

ORG = UUID("01000000-0000-4000-8000-000000000001")
DIV = UUID("02000000-0000-4000-8000-000000000002")
DOCS = UUID("02000000-0000-4000-8000-000000000003")
FIN = UUID("02000000-0000-4000-8000-000000000004")
ANA = UUID("00000000-0000-4000-8000-000000000005")
ION = UUID("00000000-0000-4000-8000-000000000006")
TATIANA = UUID("00000000-0000-4000-8000-000000000007")
SERGIU = UUID("00000000-0000-4000-8000-000000000008")
REQUIREMENT = UUID("0d000000-0000-4000-8000-000000000001")


def _requirement(**overrides: object) -> CoverageRequirement:
    values: dict[str, object] = {
        "id": REQUIREMENT,
        "org_unit_id": DOCS,
        "role": "document_specialist",
        "required_staff": 2,
        "required_fte": Decimal("0"),
        "applies_on": CoverageAppliesOn.WORKING_DAYS,
        "severity": CoverageSeverity.HARD,
        "effective_from": date(2026, 1, 1),
    }
    values.update(overrides)
    return CoverageRequirement(**values)  # type: ignore[arg-type]


def _employee(
    employee_id: UUID,
    schedule: WorkSchedule,
    *,
    unit: UUID = DOCS,
    role: str | None = "document_specialist",
    status: CoverageEmployeeStatus = CoverageEmployeeStatus.ACTIVE,
    contract_starts_on: date = date(2020, 1, 20),
    contract_ends_on: date | None = None,
    last_working_day: date | None = None,
    path: tuple[UUID, ...] = (ORG, DIV, DOCS),
) -> CoverageEmployee:
    return CoverageEmployee(
        id=employee_id,
        org_unit_path=path,
        role=role,
        status=status,
        contract_starts_on=contract_starts_on,
        contract_ends_on=contract_ends_on,
        last_working_day=last_working_day,
        schedule=schedule,
    )


def _annual(
    absence_id: UUID,
    employee_id: UUID,
    start: date,
    end: date,
    *,
    status: AbsenceStatus = AbsenceStatus.PLANNED,
) -> AbsenceInterval:
    return AbsenceInterval(
        id=absence_id,
        employee_id=employee_id,
        absence_type=AbsenceCode.ANNUAL,
        period=DateRange(start, end),
        unit=AbsenceUnit.CALENDAR_DAYS,
        status=status,
    )


def _w2_docs(
    std_schedule: WorkSchedule, rotation_schedule: WorkSchedule
) -> tuple[CoverageEmployee, ...]:
    return (
        _employee(ANA, std_schedule),
        _employee(ION, std_schedule),
        _employee(TATIANA, rotation_schedule),
        _employee(SERGIU, std_schedule),
    )


def test_w2_seed_conflict_vector_matches_every_per_day_present_count(
    std_schedule: WorkSchedule,
    rotation_schedule: WorkSchedule,
    w2_calendar: HolidayCalendar,
) -> None:
    period = DateRange(date(2026, 7, 20), date(2026, 7, 28))
    result = compute_coverage(
        period=period,
        requirements=(_requirement(),),
        employees=_w2_docs(std_schedule, rotation_schedule),
        absences=(
            _annual(UUID(int=101), ION, date(2026, 7, 20), date(2026, 7, 24)),
            _annual(UUID(int=102), SERGIU, date(2026, 7, 21), date(2026, 7, 22)),
        ),
        calendar=w2_calendar,
        candidate=ProjectedAbsence(
            employee_id=ANA,
            unit=AbsenceUnit.CALENDAR_DAYS,
        ),
    )

    required_checks = [check for check in result.checks if check.required]
    assert [check.present_staff for check in required_checks] == [2, 1, 0, 1, 2, 2, 3]
    assert [check.day for check in required_checks] == [
        date(2026, 7, 20),
        date(2026, 7, 21),
        date(2026, 7, 22),
        date(2026, 7, 23),
        date(2026, 7, 24),
        date(2026, 7, 27),
        date(2026, 7, 28),
    ]
    assert result.ok is False
    assert result.requirement_configured is True
    assert result.required_staff == 2
    assert result.present_staff == 0
    assert result.shortfall == 2
    assert result.affected_units == (DOCS,)


def test_independent_fte_fixture_keeps_headcount_but_fails_on_fte(
    std_schedule: WorkSchedule,
    hourly_schedule: WorkSchedule,
    w2_calendar: HolidayCalendar,
) -> None:
    e1 = _employee(ANA, std_schedule, role=None)  # type: ignore[arg-type]
    e2 = _employee(ION, std_schedule, role=None)  # type: ignore[arg-type]
    e3 = _employee(TATIANA, hourly_schedule, role=None)  # type: ignore[arg-type]
    e4 = _employee(SERGIU, std_schedule, role=None)  # type: ignore[arg-type]
    requirement = _requirement(
        role=None,
        required_staff=2,
        required_fte=Decimal("2.0"),
        days_of_week=(1, 2, 3, 4, 5),
    )
    period = DateRange(date(2026, 3, 16), date(2026, 3, 18))

    result = compute_coverage(
        period=period,
        requirements=(requirement,),
        employees=(e1, e2, e3, e4),
        absences=(
            _annual(UUID(int=201), ION, date(2026, 3, 18), date(2026, 3, 20)),
            _annual(UUID(int=202), SERGIU, date(2026, 3, 16), date(2026, 3, 17)),
        ),
        calendar=w2_calendar,
        candidate=ProjectedAbsence(employee_id=ANA, unit=AbsenceUnit.CALENDAR_DAYS),
    )

    assert [check.present_staff for check in result.checks] == [2, 2, 2]
    assert [check.present_fte for check in result.checks] == [
        Decimal("1.5"),
        Decimal("1.5"),
        Decimal("1.5"),
    ]
    assert [check.shortfall_fte for check in result.checks] == [
        Decimal("0.5"),
        Decimal("0.5"),
        Decimal("0.5"),
    ]
    assert result.ok is False
    assert result.required_staff == 2
    assert result.present_staff == 2
    assert result.shortfall == 0
    assert result.required_fte == Decimal("2.0")
    assert result.present_fte == Decimal("1.5")
    assert result.shortfall_fte == Decimal("0.5")
    assert result.affected_units == (DOCS,)


def test_equality_satisfies_the_requirement(
    std_schedule: WorkSchedule, w2_calendar: HolidayCalendar
) -> None:
    employee = _employee(ANA, std_schedule, role=None)  # type: ignore[arg-type]
    requirement = _requirement(role=None, required_staff=1, required_fte=Decimal("1.0"))

    result = compute_coverage(
        period=DateRange(date(2026, 3, 16), date(2026, 3, 16)),
        requirements=(requirement,),
        employees=(employee,),
        absences=(),
        calendar=w2_calendar,
    )

    assert result.checks[0].present_staff == 1
    assert result.checks[0].present_fte == Decimal("1.0")
    assert result.checks[0].shortfall_staff == 0
    assert result.checks[0].shortfall_fte == 0
    assert result.checks[0].ok is True
    assert result.ok is True


def test_a_holiday_is_not_a_required_working_day_but_an_all_days_requirement_can_include_it(
    std_schedule: WorkSchedule, w2_calendar: HolidayCalendar
) -> None:
    employee = _employee(ANA, std_schedule, role=None)  # type: ignore[arg-type]
    holiday = DateRange(date(2026, 4, 13), date(2026, 4, 13))
    working_days = _requirement(role=None, required_staff=1)
    all_days = _requirement(
        id=UUID(int=999),
        role=None,
        required_staff=1,
        applies_on=CoverageAppliesOn.ALL_DAYS,
        includes_holidays=True,
    )

    without_holiday = compute_coverage(
        period=holiday,
        requirements=(working_days,),
        employees=(employee,),
        absences=(),
        calendar=w2_calendar,
    )
    with_holiday = compute_coverage(
        period=holiday,
        requirements=(all_days,),
        employees=(employee,),
        absences=(),
        calendar=w2_calendar,
    )

    assert without_holiday.checks[0].required is False
    assert without_holiday.checks[0].ok is True
    assert without_holiday.ok is True
    assert with_holiday.checks[0].required is True
    assert with_holiday.checks[0].present_staff == 1
    assert with_holiday.ok is True


def test_no_requirement_is_treated_as_covered(
    std_schedule: WorkSchedule, w2_calendar: HolidayCalendar
) -> None:
    employee = _employee(ANA, std_schedule)

    result = compute_coverage(
        period=DateRange(date(2026, 3, 16), date(2026, 3, 18)),
        requirements=(),
        employees=(employee,),
        absences=(),
        calendar=w2_calendar,
    )

    assert result.requirement_configured is False
    assert result.ok is True
    assert result.required_staff == 0
    assert result.present_staff == 0
    assert result.shortfall == 0
    assert result.affected_units == ()
    assert result.checks == ()


def test_a_soft_requirement_raises_an_alert_without_failing_coverage(
    std_schedule: WorkSchedule, w2_calendar: HolidayCalendar
) -> None:
    employee = _employee(ANA, std_schedule, role=None)  # type: ignore[arg-type]
    soft = _requirement(
        role=None,
        required_staff=2,
        severity=CoverageSeverity.SOFT,
    )

    result = compute_coverage(
        period=DateRange(date(2026, 3, 16), date(2026, 3, 16)),
        requirements=(soft,),
        employees=(employee,),
        absences=(),
        calendar=w2_calendar,
    )

    assert result.ok is True
    assert result.requirement_configured is True
    assert result.shortfall == 0
    assert len(result.soft_alerts) == 1
    assert result.soft_alerts[0].shortfall_staff == 1


def test_scope_filters_exclude_other_units_roles_contracts_and_terminated_employees(
    std_schedule: WorkSchedule, w2_calendar: HolidayCalendar
) -> None:
    requirement = _requirement(required_staff=1)
    employee = _employee(ANA, std_schedule)

    other_unit = compute_coverage(
        period=DateRange(date(2026, 3, 16), date(2026, 3, 16)),
        requirements=(_requirement(org_unit_id=FIN),),
        employees=(employee,),
        absences=(),
        calendar=w2_calendar,
    )
    other_role = compute_coverage(
        period=DateRange(date(2026, 3, 16), date(2026, 3, 16)),
        requirements=(_requirement(role="finance"),),
        employees=(employee,),
        absences=(),
        calendar=w2_calendar,
    )
    terminated = compute_coverage(
        period=DateRange(date(2026, 3, 16), date(2026, 3, 16)),
        requirements=(requirement,),
        employees=(
            _employee(
                ANA,
                std_schedule,
                status=CoverageEmployeeStatus.TERMINATED,
                contract_ends_on=date(2026, 3, 15),
            ),
        ),
        absences=(),
        calendar=w2_calendar,
    )
    before_contract = compute_coverage(
        period=DateRange(date(2026, 3, 16), date(2026, 3, 16)),
        requirements=(requirement,),
        employees=(_employee(ANA, std_schedule, contract_starts_on=date(2026, 4, 1)),),
        absences=(),
        calendar=w2_calendar,
    )

    assert other_unit.ok is False
    assert other_role.ok is False
    assert terminated.ok is False
    assert before_contract.ok is False
    assert other_unit.checks[0].present_staff == 0


def test_a_leaving_employee_counts_through_the_last_working_day(
    std_schedule: WorkSchedule, w2_calendar: HolidayCalendar
) -> None:
    requirement = _requirement(role=None, required_staff=1)
    employee = _employee(
        ANA,
        std_schedule,
        status=CoverageEmployeeStatus.LEAVING,
        last_working_day=date(2026, 3, 17),
    )
    period = DateRange(date(2026, 3, 16), date(2026, 3, 18))

    result = compute_coverage(
        period=period,
        requirements=(requirement,),
        employees=(employee,),
        absences=(),
        calendar=w2_calendar,
    )

    assert [check.present_staff for check in result.checks] == [1, 1, 0]
    assert result.ok is False


def test_an_on_leave_employee_is_excluded_from_the_present_population(
    std_schedule: WorkSchedule, w2_calendar: HolidayCalendar
) -> None:
    requirement = _requirement(role=None, required_staff=1)
    employee = _employee(ANA, std_schedule, status=CoverageEmployeeStatus.ON_LEAVE)

    result = compute_coverage(
        period=DateRange(date(2026, 3, 16), date(2026, 3, 16)),
        requirements=(requirement,),
        employees=(employee,),
        absences=(),
        calendar=w2_calendar,
    )

    assert result.checks[0].present_staff == 0
    assert result.ok is False


def test_cancelled_absences_do_not_reduce_presence(
    std_schedule: WorkSchedule, w2_calendar: HolidayCalendar
) -> None:
    employee = _employee(ANA, std_schedule, role=None)  # type: ignore[arg-type]
    requirement = _requirement(role=None, required_staff=1)
    day = DateRange(date(2026, 3, 16), date(2026, 3, 16))

    planned = compute_coverage(
        period=day,
        requirements=(requirement,),
        employees=(employee,),
        absences=(_annual(UUID(int=301), ANA, date(2026, 3, 16), date(2026, 3, 16)),),
        calendar=w2_calendar,
    )
    cancelled = compute_coverage(
        period=day,
        requirements=(requirement,),
        employees=(employee,),
        absences=(
            _annual(
                UUID(int=301),
                ANA,
                date(2026, 3, 16),
                date(2026, 3, 16),
                status=AbsenceStatus.CANCELLED,
            ),
        ),
        calendar=w2_calendar,
    )

    assert planned.checks[0].present_staff == 0
    assert cancelled.checks[0].present_staff == 1


def test_partial_hours_keep_headcount_and_reduce_fte(
    std_schedule: WorkSchedule, w2_calendar: HolidayCalendar
) -> None:
    employee = _employee(ANA, std_schedule, role=None)  # type: ignore[arg-type]
    requirement = _requirement(role=None, required_staff=1)
    time_off = AbsenceInterval(
        id=UUID(int=302),
        employee_id=ANA,
        absence_type=AbsenceCode.TIME_OFF,
        period=DateRange(date(2026, 3, 16), date(2026, 3, 16)),
        unit=AbsenceUnit.HOURS,
        status=AbsenceStatus.PLANNED,
        daily_hours={date(2026, 3, 16): Decimal("2")},
    )

    result = compute_coverage(
        period=DateRange(date(2026, 3, 16), date(2026, 3, 16)),
        requirements=(requirement,),
        employees=(employee,),
        absences=(time_off,),
        calendar=w2_calendar,
    )

    assert result.checks[0].present_staff == 1
    assert result.checks[0].present_fte == Decimal("0.75")
    assert result.checks[0].ok is True


def test_an_hourly_projection_subtracts_the_requested_hours(
    hourly_schedule: WorkSchedule, w2_calendar: HolidayCalendar
) -> None:
    employee = _employee(ANA, hourly_schedule, role=None)  # type: ignore[arg-type]
    requirement = _requirement(role=None, required_staff=1)

    result = compute_coverage(
        period=DateRange(date(2026, 3, 16), date(2026, 3, 16)),
        requirements=(requirement,),
        employees=(employee,),
        absences=(),
        calendar=w2_calendar,
        candidate=ProjectedAbsence(
            employee_id=ANA,
            unit=AbsenceUnit.HOURS,
            daily_hours={date(2026, 3, 16): Decimal("1")},
        ),
    )

    assert result.checks[0].present_staff == 1
    assert result.checks[0].present_fte == Decimal("0.375")


def test_all_applicable_requirements_must_pass_and_affected_units_are_sorted(
    std_schedule: WorkSchedule, w2_calendar: HolidayCalendar
) -> None:
    employee = _employee(ANA, std_schedule, role=None)  # type: ignore[arg-type]
    passing = _requirement(id=UUID(int=401), role=None, required_staff=1)
    failing = _requirement(id=UUID(int=402), role=None, required_staff=2)

    result = compute_coverage(
        period=DateRange(date(2026, 3, 16), date(2026, 3, 16)),
        requirements=(failing, passing),
        employees=(employee,),
        absences=(),
        calendar=w2_calendar,
    )

    assert [check.requirement_id for check in result.checks] == [UUID(int=401), UUID(int=402)]
    assert [check.ok for check in result.checks] == [True, False]
    assert result.ok is False
    assert result.affected_units == (DOCS,)


def test_days_of_week_and_effective_ranges_restrict_required_days(
    std_schedule: WorkSchedule, w2_calendar: HolidayCalendar
) -> None:
    employee = _employee(ANA, std_schedule, role=None)  # type: ignore[arg-type]
    requirement = _requirement(
        role=None,
        required_staff=1,
        days_of_week=(2,),
        effective_from=date(2026, 3, 17),
    )
    period = DateRange(date(2026, 3, 16), date(2026, 3, 18))

    result = compute_coverage(
        period=period,
        requirements=(requirement,),
        employees=(employee,),
        absences=(),
        calendar=w2_calendar,
    )

    assert [(check.day, check.required) for check in result.checks] == [
        (date(2026, 3, 17), True),
        (date(2026, 3, 18), False),
    ]
    assert result.ok is True


def test_coverage_requirement_validation() -> None:
    with pytest.raises(InvariantViolation) as staff:
        _requirement(required_staff=-1)
    assert staff.value.code == "coverage.requirement.staff.invalid"

    with pytest.raises(InvariantViolation) as fte:
        _requirement(required_fte=Decimal("-1"))
    assert fte.value.code == "coverage.requirement.fte.invalid"

    with pytest.raises(InvariantViolation) as weekdays:
        _requirement(days_of_week=(0, 8))
    assert weekdays.value.code == "coverage.requirement.days.invalid"

    with pytest.raises(InvariantViolation) as effective:
        _requirement(effective_from=date(2026, 2, 1), effective_to=date(2026, 2, 1))
    assert effective.value.code == "coverage.requirement.effective_range.invalid"


def test_a_transferred_working_saturday_is_required_and_staffed(
    std_schedule: WorkSchedule, w2_calendar: HolidayCalendar
) -> None:
    saturday = date(2026, 5, 16)
    calendar = replace(w2_calendar, working_day_overrides=frozenset({saturday}))
    employee = _employee(ANA, std_schedule, role=None)  # type: ignore[arg-type]
    requirement = _requirement(role=None, required_staff=1)

    result = compute_coverage(
        period=DateRange(saturday, saturday),
        requirements=(requirement,),
        employees=(employee,),
        absences=(),
        calendar=calendar,
    )

    assert result.checks[0].required is True
    assert result.checks[0].present_staff == 1
    assert result.checks[0].present_fte == Decimal("1.0")
    assert result.ok is True


def test_a_full_day_absence_zeroes_presence_and_fte(
    std_schedule: WorkSchedule, w2_calendar: HolidayCalendar
) -> None:
    employee = _employee(ANA, std_schedule, role=None)  # type: ignore[arg-type]
    requirement = _requirement(role=None, required_staff=1)

    result = compute_coverage(
        period=DateRange(date(2026, 3, 16), date(2026, 3, 16)),
        requirements=(requirement,),
        employees=(employee,),
        absences=(_annual(UUID(int=303), ANA, date(2026, 3, 16), date(2026, 3, 16)),),
        calendar=w2_calendar,
    )

    assert result.checks[0].present_staff == 0
    assert result.checks[0].present_fte == Decimal("0.0")
    assert result.checks[0].ok is False


def test_a_cross_year_coverage_range_is_rejected(
    std_schedule: WorkSchedule, w2_calendar: HolidayCalendar
) -> None:
    employee = _employee(ANA, std_schedule, role=None)  # type: ignore[arg-type]

    with pytest.raises(InvariantViolation) as raised:
        compute_coverage(
            period=DateRange(date(2026, 12, 24), date(2027, 1, 2)),
            requirements=(_requirement(role=None, required_staff=1),),
            employees=(employee,),
            absences=(),
            calendar=w2_calendar,
        )
    assert raised.value.code == "calendar.scope.invalid"


def test_non_required_days_have_no_shortfall_and_are_ok(
    std_schedule: WorkSchedule, w2_calendar: HolidayCalendar
) -> None:
    employee = _employee(ANA, std_schedule, role=None)  # type: ignore[arg-type]
    requirement = _requirement(role=None, required_staff=2)

    result = compute_coverage(
        period=DateRange(date(2026, 3, 14), date(2026, 3, 15)),
        requirements=(requirement,),
        employees=(employee,),
        absences=(),
        calendar=w2_calendar,
    )

    assert all(not check.required for check in result.checks)
    assert all(check.shortfall_staff == 0 for check in result.checks)
    assert all(check.shortfall_fte == Decimal("0") for check in result.checks)
    assert all(check.ok for check in result.checks)
    assert result.ok is True
    assert result.shortfall == 0


def test_working_days_with_includes_holidays_excludes_a_weekly_employee(
    std_schedule: WorkSchedule, w2_calendar: HolidayCalendar
) -> None:
    employee = _employee(ANA, std_schedule, role=None)  # type: ignore[arg-type]
    requirement = _requirement(
        role=None,
        required_staff=1,
        includes_holidays=True,
    )
    holiday = DateRange(date(2026, 4, 13), date(2026, 4, 13))

    result = compute_coverage(
        period=holiday,
        requirements=(requirement,),
        employees=(employee,),
        absences=(),
        calendar=w2_calendar,
    )

    assert result.checks[0].required is True
    assert result.checks[0].present_staff == 0
    assert result.checks[0].ok is False
    assert result.ok is False


def test_a_schedule_gap_on_a_required_day_fails_closed(
    std_schedule: WorkSchedule, w2_calendar: HolidayCalendar
) -> None:
    short = replace(std_schedule, effective_to=date(2026, 3, 16))
    employee = _employee(ANA, short, role=None)  # type: ignore[arg-type]
    requirement = _requirement(role=None, required_staff=1)

    with pytest.raises(InvariantViolation) as raised:
        compute_coverage(
            period=DateRange(date(2026, 3, 16), date(2026, 3, 16)),
            requirements=(requirement,),
            employees=(employee,),
            absences=(),
            calendar=w2_calendar,
        )
    assert raised.value.code == "schedule.not_effective"


def test_an_explicit_days_of_week_requirement_ignores_a_working_override(
    std_schedule: WorkSchedule, w2_calendar: HolidayCalendar
) -> None:
    saturday = date(2026, 5, 16)
    calendar = replace(w2_calendar, working_day_overrides=frozenset({saturday}))
    employee = _employee(ANA, std_schedule, role=None)  # type: ignore[arg-type]
    monday_only = _requirement(role=None, required_staff=1, days_of_week=(1,))

    result = compute_coverage(
        period=DateRange(saturday, saturday),
        requirements=(monday_only,),
        employees=(employee,),
        absences=(),
        calendar=calendar,
    )

    assert result.checks[0].required is False
    assert result.ok is True


def test_coverage_status_mirrors_the_employee_lifecycle_vocabulary() -> None:
    from staffloop.domain.people.employee import EmployeeStatus

    assert {status.value for status in CoverageEmployeeStatus} == {
        status.value for status in EmployeeStatus
    }


def test_requirement_effective_to_is_exclusive(
    std_schedule: WorkSchedule, w2_calendar: HolidayCalendar
) -> None:
    employee = _employee(ANA, std_schedule, role=None)  # type: ignore[arg-type]
    requirement = _requirement(
        role=None,
        required_staff=1,
        effective_to=date(2026, 3, 17),
    )

    result = compute_coverage(
        period=DateRange(date(2026, 3, 16), date(2026, 3, 18)),
        requirements=(requirement,),
        employees=(employee,),
        absences=(),
        calendar=w2_calendar,
    )

    assert [check.day for check in result.checks] == [date(2026, 3, 16)]


def test_a_projection_only_applies_inside_its_request_period(
    std_schedule: WorkSchedule, w2_calendar: HolidayCalendar
) -> None:
    employee = _employee(ANA, std_schedule, role=None)  # type: ignore[arg-type]
    requirement = _requirement(role=None, required_staff=1)

    result = compute_coverage(
        period=DateRange(date(2026, 3, 16), date(2026, 3, 20)),
        requirements=(requirement,),
        employees=(employee,),
        absences=(),
        calendar=w2_calendar,
        candidate=ProjectedAbsence(
            employee_id=ANA,
            unit=AbsenceUnit.CALENDAR_DAYS,
            period=DateRange(date(2026, 3, 16), date(2026, 3, 18)),
        ),
    )

    assert [check.present_staff for check in result.checks] == [0, 0, 0, 1, 1]
