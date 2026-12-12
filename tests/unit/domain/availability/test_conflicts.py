"""Availability conflict classification (SPEC/14 §6.2–§6.4).

The engine returns stable conflict codes and severities. It does not decide approval: the
policy engine maps these codes to facts and rules.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import date
from decimal import Decimal
from uuid import UUID

import pytest

from staffloop.domain.absences.absence import AbsenceStatus
from staffloop.domain.absences.absence_type import AbsenceCode, AbsenceUnit
from staffloop.domain.availability.blackout import BlackoutPeriod, match_blackouts
from staffloop.domain.availability.calendar import HolidayCalendar
from staffloop.domain.availability.conflicts import (
    Conflict,
    ConflictCode,
    ConflictSeverity,
    classify_conflicts,
    find_conflicting_overlaps,
    sick_during_annual_overlaps,
)
from staffloop.domain.availability.coverage import (
    CoverageAppliesOn,
    CoverageEmployee,
    CoverageEmployeeStatus,
    CoverageRequirement,
    CoverageSeverity,
    compute_coverage,
)
from staffloop.domain.availability.duration import ChargedDuration, calculate_duration
from staffloop.domain.availability.intervals import AbsenceInterval
from staffloop.domain.availability.schedule import WorkSchedule
from staffloop.domain.shared.errors import InvariantViolation
from staffloop.domain.shared.value_objects import DateRange

pytestmark = pytest.mark.unit

ORG = UUID("01000000-0000-4000-8000-000000000001")
DOCS = UUID("02000000-0000-4000-8000-000000000003")
ANA = UUID("00000000-0000-4000-8000-000000000005")
ION = UUID("00000000-0000-4000-8000-000000000006")
UNIT_PATH = (ORG, DOCS)
PERIOD = DateRange(date(2026, 3, 16), date(2026, 3, 18))


def _absence(
    absence_id: UUID,
    *,
    employee_id: UUID = ANA,
    absence_type: AbsenceCode = AbsenceCode.SICK,
    start: date = date(2026, 3, 17),
    end: date = date(2026, 3, 17),
    unit: AbsenceUnit = AbsenceUnit.CALENDAR_DAYS,
    status: AbsenceStatus = AbsenceStatus.PLANNED,
    daily_hours: dict[date, Decimal] | None = None,
) -> AbsenceInterval:
    return AbsenceInterval(
        id=absence_id,
        employee_id=employee_id,
        absence_type=absence_type,
        period=DateRange(start, end),
        unit=unit,
        status=status,
        daily_hours=daily_hours,
    )


def _duration(
    amount: Decimal = Decimal("3"), unit: AbsenceUnit = AbsenceUnit.CALENDAR_DAYS
) -> ChargedDuration:
    return ChargedDuration(
        unit=unit,
        calendar_days=3,
        working_days=3,
        hours=amount if unit is AbsenceUnit.HOURS else Decimal("24"),
        charged_amount=amount,
        holiday_dates=(),
    )


def _classify(**overrides: object) -> tuple[Conflict, ...]:
    values: dict[str, object] = {
        "duration": _duration(),
        "period": PERIOD,
        "absence_type": AbsenceCode.ANNUAL,
        "employee_id": ANA,
        "schedule": None,
    }
    values.update(overrides)
    return classify_conflicts(**values)  # type: ignore[arg-type]


def test_overlap_is_inclusive_and_adjacent_or_cancelled_absences_do_not_conflict() -> None:
    inclusive = _absence(
        UUID(int=1),
        absence_type=AbsenceCode.ANNUAL,
        start=date(2026, 3, 18),
        end=date(2026, 3, 20),
    )
    adjacent = _absence(
        UUID(int=2),
        absence_type=AbsenceCode.ANNUAL,
        start=date(2026, 3, 19),
        end=date(2026, 3, 20),
    )
    cancelled = _absence(
        UUID(int=3),
        absence_type=AbsenceCode.ANNUAL,
        start=date(2026, 3, 17),
        end=date(2026, 3, 17),
        status=AbsenceStatus.CANCELLED,
    )

    assert find_conflicting_overlaps(
        employee_id=ANA, period=PERIOD, absence_type=AbsenceCode.ANNUAL, absences=(inclusive,)
    ) == (inclusive,)
    assert (
        find_conflicting_overlaps(
            employee_id=ANA, period=PERIOD, absence_type=AbsenceCode.ANNUAL, absences=(adjacent,)
        )
        == ()
    )
    assert (
        find_conflicting_overlaps(
            employee_id=ANA, period=PERIOD, absence_type=AbsenceCode.ANNUAL, absences=(cancelled,)
        )
        == ()
    )


def test_another_employees_absence_does_not_conflict() -> None:
    other = _absence(UUID(int=4), employee_id=ION, start=date(2026, 3, 16), end=date(2026, 3, 18))

    assert (
        find_conflicting_overlaps(
            employee_id=ANA, period=PERIOD, absence_type=AbsenceCode.ANNUAL, absences=(other,)
        )
        == ()
    )


def test_sick_during_annual_leave_is_a_separate_edge_case_not_an_overlap_conflict() -> None:
    annual = _absence(
        UUID(int=5),
        absence_type=AbsenceCode.ANNUAL,
        start=date(2026, 3, 16),
        end=date(2026, 3, 18),
    )

    assert (
        find_conflicting_overlaps(
            employee_id=ANA, period=PERIOD, absence_type=AbsenceCode.SICK, absences=(annual,)
        )
        == ()
    )
    assert sick_during_annual_overlaps(
        employee_id=ANA,
        period=PERIOD,
        absence_type=AbsenceCode.SICK,
        absences=(annual,),
    ) == (annual,)


def test_annual_over_an_existing_sick_recording_is_a_hard_overlap() -> None:
    sick = _absence(
        UUID(int=6),
        absence_type=AbsenceCode.SICK,
        start=date(2026, 3, 16),
        end=date(2026, 3, 18),
    )

    assert find_conflicting_overlaps(
        employee_id=ANA, period=PERIOD, absence_type=AbsenceCode.ANNUAL, absences=(sick,)
    ) == (sick,)


def test_a_same_type_overlap_is_a_hard_conflict() -> None:
    annual = _absence(
        UUID(int=7),
        absence_type=AbsenceCode.ANNUAL,
        start=date(2026, 3, 17),
        end=date(2026, 3, 17),
    )

    conflicts = _classify(existing_absences=(annual,))

    assert [conflict.code for conflict in conflicts] == [
        ConflictCode.SCHEDULE_NOT_EFFECTIVE,
        ConflictCode.OVERLAP_EXISTING_ABSENCE,
    ]
    assert conflicts[1].severity is ConflictSeverity.HARD
    assert conflicts[1].details["absence_ids"] == (str(UUID(int=7)),)


def test_schedule_must_cover_every_date_in_the_range(
    std_schedule: WorkSchedule,
) -> None:
    short_version = replace(std_schedule, effective_to=date(2026, 3, 17))

    missing = _classify(schedule=None)
    partial = _classify(schedule=short_version)

    assert [conflict.code for conflict in missing] == [ConflictCode.SCHEDULE_NOT_EFFECTIVE]
    assert [conflict.code for conflict in partial] == [ConflictCode.SCHEDULE_NOT_EFFECTIVE]


def test_requested_hours_may_not_exceed_scheduled_capacity(
    std_schedule: WorkSchedule, w2_calendar: HolidayCalendar
) -> None:
    requested = {
        date(2026, 3, 16): Decimal("9"),
        date(2026, 3, 17): Decimal("0"),
        date(2026, 3, 18): Decimal("0"),
    }

    conflicts = _classify(
        duration=_duration(Decimal("9"), AbsenceUnit.HOURS),
        schedule=std_schedule,
        requested_hours=requested,
        calendar=w2_calendar,
    )

    assert [conflict.code for conflict in conflicts] == [ConflictCode.SCHEDULE_CAPACITY]
    assert conflicts[0].details["date"] == "2026-03-16"
    assert conflicts[0].details["available_hours"] == "8"


def test_existing_hours_reduce_the_available_capacity(
    std_schedule: WorkSchedule, w2_calendar: HolidayCalendar
) -> None:
    other_hours = _absence(
        UUID(int=8),
        absence_type=AbsenceCode.ANNUAL,
        unit=AbsenceUnit.HOURS,
        start=date(2026, 3, 16),
        end=date(2026, 3, 16),
        daily_hours={date(2026, 3, 16): Decimal("2")},
    )
    requested = {
        date(2026, 3, 16): Decimal("7"),
        date(2026, 3, 17): Decimal("0"),
        date(2026, 3, 18): Decimal("0"),
    }

    conflicts = _classify(
        duration=_duration(Decimal("7"), AbsenceUnit.HOURS),
        absence_type=AbsenceCode.SICK,
        schedule=std_schedule,
        existing_absences=(other_hours,),
        requested_hours=requested,
        calendar=w2_calendar,
    )

    assert [conflict.code for conflict in conflicts] == [ConflictCode.SCHEDULE_CAPACITY]
    assert conflicts[0].details["available_hours"] == "6"


def test_an_hours_request_without_a_daily_distribution_fails_closed(
    std_schedule: WorkSchedule, w2_calendar: HolidayCalendar
) -> None:
    conflicts = _classify(
        duration=_duration(Decimal("4"), AbsenceUnit.HOURS),
        schedule=std_schedule,
        calendar=w2_calendar,
    )

    assert ConflictCode.SCHEDULE_CAPACITY in [conflict.code for conflict in conflicts]
    assert conflicts[0].details["reason"] == "daily_hours_missing"


def test_zero_charged_duration_is_invalid(
    std_schedule: WorkSchedule,
) -> None:
    zero = _duration(Decimal("0"))

    conflicts = _classify(duration=zero, schedule=std_schedule)

    assert [conflict.code for conflict in conflicts] == [ConflictCode.INVALID_DURATION]
    assert conflicts[0].severity is ConflictSeverity.HARD


def test_balance_shortfall_includes_the_amounts_and_exact_balance_is_enough(
    std_schedule: WorkSchedule,
) -> None:
    short = _classify(schedule=std_schedule, balance_available=Decimal("2"))
    exact = _classify(schedule=std_schedule, balance_available=Decimal("3"))

    assert [conflict.code for conflict in short] == [ConflictCode.BALANCE_SHORTFALL]
    assert short[0].details == {"requested": "3", "available": "2", "shortfall": "1"}
    assert exact == ()


def test_coverage_and_blackout_conflicts_are_soft(
    std_schedule: WorkSchedule, w2_calendar: HolidayCalendar
) -> None:
    employee = CoverageEmployee(
        id=ANA,
        org_unit_path=UNIT_PATH,
        role=None,
        status=CoverageEmployeeStatus.ACTIVE,
        contract_starts_on=date(2020, 1, 20),
        contract_ends_on=None,
        last_working_day=None,
        schedule=std_schedule,
    )
    requirement = CoverageRequirement(
        id=UUID(int=501),
        org_unit_id=DOCS,
        role=None,
        required_staff=2,
        required_fte=Decimal("0"),
        applies_on=CoverageAppliesOn.WORKING_DAYS,
        severity=CoverageSeverity.HARD,
        effective_from=date(2026, 1, 1),
    )
    coverage = compute_coverage(
        period=PERIOD,
        requirements=(requirement,),
        employees=(employee,),
        absences=(),
        calendar=w2_calendar,
    )
    blackout = match_blackouts(
        blackouts=(
            BlackoutPeriod(
                id=UUID(int=601),
                org_unit_id=DOCS,
                starts_on=date(2026, 3, 17),
                ends_on=date(2026, 3, 17),
                absence_types=frozenset({AbsenceCode.ANNUAL}),
                blocks_auto_approve=True,
                allows_exceptions=True,
                reason_code="audit_peak",
            ),
        ),
        period=PERIOD,
        absence_type=AbsenceCode.ANNUAL,
        unit_path=UNIT_PATH,
    )

    conflicts = _classify(schedule=std_schedule, coverage=coverage, blackout=blackout)

    assert [conflict.code for conflict in conflicts] == [
        ConflictCode.COVERAGE_SHORTFALL,
        ConflictCode.BLACKOUT,
    ]
    assert [conflict.severity for conflict in conflicts] == [
        ConflictSeverity.SOFT,
        ConflictSeverity.SOFT,
    ]
    assert conflicts[0].details["shortfall"] == 1
    assert conflicts[1].details["ids"] == (str(UUID(int=601)),)


def test_hard_conflicts_have_a_stable_code_order(
    std_schedule: WorkSchedule,
) -> None:
    conflicts = _classify(
        schedule=std_schedule,
        existing_absences=(
            _absence(
                UUID(int=9),
                absence_type=AbsenceCode.ANNUAL,
                start=date(2026, 3, 17),
                end=date(2026, 3, 17),
            ),
        ),
        balance_available=Decimal("0"),
    )

    assert [conflict.code for conflict in conflicts] == [
        ConflictCode.OVERLAP_EXISTING_ABSENCE,
        ConflictCode.BALANCE_SHORTFALL,
    ]
    assert [conflict.severity for conflict in conflicts] == [
        ConflictSeverity.HARD,
        ConflictSeverity.HARD,
    ]


def test_document_and_policy_codes_keep_their_canonical_severity() -> None:
    assert Conflict(ConflictCode.DOCUMENT_MISSING).severity is ConflictSeverity.GATE
    assert Conflict(ConflictCode.INVALID_RANGE).severity is ConflictSeverity.HARD
    assert Conflict(ConflictCode.COVERAGE_SHORTFALL).severity is ConflictSeverity.SOFT
    assert Conflict(ConflictCode.FIRST_YEAR_GATE).severity is ConflictSeverity.HARD


def test_a_holiday_only_annual_range_is_an_invalid_duration(
    std_schedule: WorkSchedule, w2_calendar: HolidayCalendar
) -> None:
    duration = calculate_duration(
        DateRange(date(2026, 4, 12), date(2026, 4, 13)),
        AbsenceUnit.CALENDAR_DAYS,
        std_schedule,
        w2_calendar,
    )

    assert duration.charged_amount == Decimal("0")
    conflicts = _classify(
        duration=duration,
        period=DateRange(date(2026, 4, 12), date(2026, 4, 13)),
        schedule=std_schedule,
    )
    assert [conflict.code for conflict in conflicts] == [ConflictCode.INVALID_DURATION]


def test_mixed_hard_and_soft_conflicts_are_ordered_by_severity(
    std_schedule: WorkSchedule, w2_calendar: HolidayCalendar
) -> None:
    employee = CoverageEmployee(
        id=ANA,
        org_unit_path=UNIT_PATH,
        role=None,
        status=CoverageEmployeeStatus.ACTIVE,
        contract_starts_on=date(2020, 1, 20),
        contract_ends_on=None,
        last_working_day=None,
        schedule=std_schedule,
    )
    coverage = compute_coverage(
        period=PERIOD,
        requirements=(
            CoverageRequirement(
                id=UUID(int=701),
                org_unit_id=DOCS,
                role=None,
                required_staff=2,
                required_fte=Decimal("0"),
                applies_on=CoverageAppliesOn.WORKING_DAYS,
                severity=CoverageSeverity.HARD,
                effective_from=date(2026, 1, 1),
            ),
        ),
        employees=(employee,),
        absences=(),
        calendar=w2_calendar,
    )
    blackout = match_blackouts(
        blackouts=(
            BlackoutPeriod(
                id=UUID(int=702),
                org_unit_id=DOCS,
                starts_on=date(2026, 3, 16),
                ends_on=date(2026, 3, 18),
                absence_types=frozenset({AbsenceCode.ANNUAL}),
                blocks_auto_approve=True,
                allows_exceptions=True,
                reason_code="audit_peak",
            ),
        ),
        period=PERIOD,
        absence_type=AbsenceCode.ANNUAL,
        unit_path=UNIT_PATH,
    )

    conflicts = _classify(
        duration=_duration(Decimal("0")),
        schedule=std_schedule,
        coverage=coverage,
        blackout=blackout,
    )

    assert [conflict.code for conflict in conflicts] == [
        ConflictCode.INVALID_DURATION,
        ConflictCode.COVERAGE_SHORTFALL,
        ConflictCode.BLACKOUT,
    ]
    assert [conflict.severity for conflict in conflicts] == [
        ConflictSeverity.HARD,
        ConflictSeverity.SOFT,
        ConflictSeverity.SOFT,
    ]


def test_an_incomplete_or_misaligned_hours_map_fails_closed(
    std_schedule: WorkSchedule,
) -> None:
    duration = _duration(Decimal("24"), AbsenceUnit.HOURS)

    for requested in (
        {},
        {date(2026, 3, 16): Decimal("24")},
        {
            date(2026, 3, 16): Decimal("8"),
            date(2026, 3, 17): Decimal("8"),
            date(2026, 3, 18): Decimal("8"),
            date(2026, 3, 19): Decimal("0"),
        },
    ):
        with pytest.raises(InvariantViolation) as raised:
            _classify(
                duration=duration,
                schedule=std_schedule,
                requested_hours=requested,
            )
        assert raised.value.code == "conflict.hours.invalid"


def test_the_hours_total_must_match_the_charged_amount(
    std_schedule: WorkSchedule,
) -> None:
    with pytest.raises(InvariantViolation) as raised:
        _classify(
            duration=_duration(Decimal("24"), AbsenceUnit.HOURS),
            schedule=std_schedule,
            requested_hours={
                date(2026, 3, 16): Decimal("8"),
                date(2026, 3, 17): Decimal("8"),
                date(2026, 3, 18): Decimal("0"),
            },
        )
    assert raised.value.code == "conflict.hours.invalid"


def test_a_working_override_saturday_has_full_capacity(
    std_schedule: WorkSchedule, w2_calendar: HolidayCalendar
) -> None:
    saturday = date(2026, 5, 16)
    calendar = replace(w2_calendar, working_day_overrides=frozenset({saturday}))
    duration = _duration(Decimal("8"), AbsenceUnit.HOURS)

    with_calendar = _classify(
        duration=duration,
        period=DateRange(saturday, saturday),
        schedule=std_schedule,
        requested_hours={saturday: Decimal("8")},
        calendar=calendar,
    )
    assert with_calendar == ()
    with pytest.raises(InvariantViolation) as raised:
        _classify(
            duration=duration,
            period=DateRange(saturday, saturday),
            schedule=std_schedule,
            requested_hours={saturday: Decimal("8")},
        )
    assert raised.value.code == "conflict.calendar_required"


def test_every_conflict_code_has_a_severity_and_a_stable_order() -> None:
    order = [Conflict(code).sort_key for code in ConflictCode]

    assert len(order) == len(set(order))
    assert all(Conflict(code).severity in set(ConflictSeverity) for code in ConflictCode)


def test_a_partial_hour_request_is_classified_from_requested_hours(
    std_schedule: WorkSchedule, w2_calendar: HolidayCalendar
) -> None:
    day = date(2026, 3, 16)
    duration = ChargedDuration(
        unit=AbsenceUnit.HOURS,
        calendar_days=1,
        working_days=1,
        hours=Decimal("2"),
        charged_amount=Decimal("2"),
        holiday_dates=(),
    )

    conflicts = classify_conflicts(
        duration=duration,
        period=DateRange(day, day),
        absence_type=AbsenceCode.TIME_OFF,
        employee_id=ANA,
        schedule=std_schedule,
        requested_hours={day: Decimal("2")},
        calendar=w2_calendar,
    )

    assert conflicts == ()


def test_a_cross_year_conflict_range_is_rejected(
    std_schedule: WorkSchedule, w2_calendar: HolidayCalendar
) -> None:
    with pytest.raises(InvariantViolation) as raised:
        classify_conflicts(
            duration=_duration(),
            period=DateRange(date(2026, 12, 24), date(2027, 1, 2)),
            absence_type=AbsenceCode.ANNUAL,
            employee_id=ANA,
            schedule=std_schedule,
            calendar=w2_calendar,
        )
    assert raised.value.code == "calendar.scope.invalid"
