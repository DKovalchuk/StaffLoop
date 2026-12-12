"""Negative-path and boundary validation for the availability value objects."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
from uuid import UUID

import pytest

from staffloop.domain.absences.absence import AbsenceStatus
from staffloop.domain.absences.absence_type import AbsenceCode, AbsenceUnit
from staffloop.domain.availability.blackout import BlackoutPeriod, match_blackouts
from staffloop.domain.availability.calendar import HolidayCalendar, Transfer
from staffloop.domain.availability.conflicts import (
    Conflict,
    classify_conflicts,
    sick_during_annual_overlaps,
)
from staffloop.domain.availability.coverage import (
    CoverageEmployee,
    CoverageEmployeeStatus,
    CoverageRequirement,
    compute_coverage,
)
from staffloop.domain.availability.duration import ChargedDuration
from staffloop.domain.availability.intervals import AbsenceInterval, ProjectedAbsence
from staffloop.domain.availability.schedule import ScheduleKind, WorkSchedule
from staffloop.domain.shared.errors import InvariantViolation
from staffloop.domain.shared.value_objects import DateRange

pytestmark = pytest.mark.unit

ORG = UUID("01000000-0000-4000-8000-000000000001")
DOCS = UUID("02000000-0000-4000-8000-000000000003")
EMPLOYEE = UUID("00000000-0000-4000-8000-000000000005")
SCHEDULE_ID = UUID("08000000-0000-4000-8000-000000000001")
CALENDAR_ID = UUID("09000000-0000-4000-8000-000000000001")


def _calendar(**overrides: object) -> HolidayCalendar:
    values: dict[str, object] = {
        "id": CALENDAR_ID,
        "country_code": "MD",
        "year": 2026,
        "version": "md-2026.1",
        "fixed_dates": frozenset({date(2026, 1, 1)}),
    }
    values.update(overrides)
    return HolidayCalendar(**values)  # type: ignore[arg-type]


def _schedule(**overrides: object) -> WorkSchedule:
    values: dict[str, object] = {
        "id": SCHEDULE_ID,
        "code": "SCH-TEST",
        "kind": ScheduleKind.WEEKLY,
        "timezone": "Europe/Chisinau",
        "effective_from": date(2026, 1, 1),
        "effective_to": None,
        "weekly_hours": Decimal("40"),
        "daily_hours": Decimal("8"),
        "workdays": (1, 2, 3, 4, 5),
        "break_minutes": 60,
        "fte": Decimal("1"),
    }
    values.update(overrides)
    return WorkSchedule(**values)  # type: ignore[arg-type]


def test_date_range_rejects_non_date_values() -> None:
    with pytest.raises(InvariantViolation) as raised:
        DateRange("2026-01-01", "2026-01-02")  # type: ignore[arg-type]
    assert raised.value.code == "date_range.invalid"


def test_calendar_rejects_malformed_transfers_and_out_of_year_hram() -> None:
    with pytest.raises(InvariantViolation) as transfer:
        _calendar(transfers=("not-a-transfer",))
    assert transfer.value.code == "calendar.transfer.invalid"

    with pytest.raises(InvariantViolation) as hram:
        _calendar(hram=date(2027, 5, 14))
    assert hram.value.code == "calendar.date.out_of_year"

    with pytest.raises(InvariantViolation) as identity:
        Transfer(moved_from=date(2026, 3, 8), moved_to=date(2026, 3, 8))
    assert identity.value.code == "calendar.conflict"


def test_calendar_rejects_transfer_source_target_cycles_and_two_targets() -> None:
    with pytest.raises(InvariantViolation) as cycle:
        _calendar(
            transfers=(
                Transfer(moved_from=date(2026, 3, 8), moved_to=date(2026, 3, 9)),
                Transfer(moved_from=date(2026, 3, 9), moved_to=date(2026, 3, 10)),
            )
        )
    assert cycle.value.code == "calendar.conflict"

    with pytest.raises(InvariantViolation) as two_targets:
        _calendar(
            transfers=(
                Transfer(moved_from=date(2026, 3, 8), moved_to=date(2026, 3, 9)),
                Transfer(moved_from=date(2026, 3, 8), moved_to=date(2026, 3, 10)),
            )
        )
    assert two_targets.value.code == "calendar.conflict"


def test_schedule_rejects_non_date_effectivity_and_non_rotation_on_duty() -> None:
    with pytest.raises(InvariantViolation) as effective:
        _schedule(effective_from="2026-01-01")
    assert effective.value.code == "schedule.effective_range.invalid"

    with pytest.raises(InvariantViolation) as on_duty:
        _schedule().is_on_duty(date(2026, 3, 16))
    assert on_duty.value.code == "schedule.rotation.required"


def test_schedule_rejects_non_date_effective_to_and_malformed_hours() -> None:
    with pytest.raises(InvariantViolation) as effective:
        _schedule(effective_to="2026-02-01")
    assert effective.value.code == "schedule.effective_range.invalid"

    with pytest.raises(InvariantViolation) as weekly:
        _schedule(weekly_hours="many")
    assert weekly.value.code == "schedule.weekly_hours.invalid"

    with pytest.raises(InvariantViolation) as zero_weekly:
        _schedule(weekly_hours=Decimal("0"))
    assert zero_weekly.value.code == "schedule.weekly_hours.invalid"

    with pytest.raises(InvariantViolation) as zero_daily:
        _schedule(daily_hours=Decimal("0"))
    assert zero_daily.value.code == "schedule.daily_hours.invalid"

    with pytest.raises(InvariantViolation) as nan_daily:
        _schedule(daily_hours=Decimal("NaN"))
    assert nan_daily.value.code == "schedule.daily_hours.invalid"

    with pytest.raises(InvariantViolation) as workdays:
        _schedule(workdays=("1",))  # type: ignore[arg-type]
    assert workdays.value.code == "schedule.workdays.invalid"


def test_off_day_hours_and_presence_are_zero() -> None:
    schedule = _schedule()

    assert schedule.scheduled_hours_on(date(2026, 3, 14)) == Decimal("0")
    assert schedule.presence_fte_on(date(2026, 3, 14)) == Decimal("0")


def test_charged_duration_rejects_invalid_fields() -> None:
    with pytest.raises(InvariantViolation) as unit:
        ChargedDuration(
            unit="days",  # type: ignore[arg-type]
            calendar_days=1,
            working_days=1,
            hours=Decimal("8"),
            charged_amount=Decimal("1"),
            holiday_dates=(),
        )
    assert unit.value.code == "duration.unit.invalid"

    with pytest.raises(InvariantViolation) as days:
        ChargedDuration(
            unit=AbsenceUnit.CALENDAR_DAYS,
            calendar_days=-1,
            working_days=0,
            hours=Decimal("0"),
            charged_amount=Decimal("0"),
            holiday_dates=(),
        )
    assert days.value.code == "duration.days.invalid"

    with pytest.raises(InvariantViolation) as hours:
        ChargedDuration(
            unit=AbsenceUnit.HOURS,
            calendar_days=1,
            working_days=1,
            hours=Decimal("NaN"),
            charged_amount=Decimal("1"),
            holiday_dates=(),
        )
    assert hours.value.code == "duration.hours.invalid"

    with pytest.raises(InvariantViolation) as charge:
        ChargedDuration(
            unit=AbsenceUnit.CALENDAR_DAYS,
            calendar_days=1,
            working_days=1,
            hours=Decimal("8"),
            charged_amount=Decimal("-1"),
            holiday_dates=(),
        )
    assert charge.value.code == "duration.charge.invalid"


def test_absence_interval_rejects_invalid_vocabulary_and_hours() -> None:
    period = DateRange(date(2026, 3, 16), date(2026, 3, 18))
    common: dict[str, object] = {
        "id": UUID(int=1),
        "employee_id": EMPLOYEE,
        "absence_type": AbsenceCode.ANNUAL,
        "period": period,
        "unit": AbsenceUnit.CALENDAR_DAYS,
        "status": AbsenceStatus.PLANNED,
    }

    with pytest.raises(InvariantViolation) as absence_type:
        AbsenceInterval(**{**common, "absence_type": "annual"})  # type: ignore[arg-type]
    assert absence_type.value.code == "interval.absence_type.invalid"

    with pytest.raises(InvariantViolation) as unit:
        AbsenceInterval(**{**common, "unit": "calendar_days"})  # type: ignore[arg-type]
    assert unit.value.code == "interval.unit.invalid"

    with pytest.raises(InvariantViolation) as status:
        AbsenceInterval(**{**common, "status": "planned"})  # type: ignore[arg-type]
    assert status.value.code == "interval.status.invalid"

    with pytest.raises(InvariantViolation) as bad_period:
        AbsenceInterval(**{**common, "period": "2026-03-16"})  # type: ignore[arg-type]
    assert bad_period.value.code == "interval.period.invalid"

    with pytest.raises(InvariantViolation) as required:
        AbsenceInterval(**{**common, "unit": AbsenceUnit.HOURS})
    assert required.value.code == "interval.daily_hours.required"

    with pytest.raises(InvariantViolation) as unexpected:
        AbsenceInterval(**{**common, "daily_hours": {date(2026, 3, 16): Decimal("2")}})
    assert unexpected.value.code == "interval.daily_hours.unexpected"

    with pytest.raises(InvariantViolation) as outside:
        AbsenceInterval(
            **{
                **common,
                "unit": AbsenceUnit.HOURS,
                "daily_hours": {date(2026, 3, 19): Decimal("2")},
            }
        )
    assert outside.value.code == "interval.date.outside_period"

    with pytest.raises(InvariantViolation) as negative:
        AbsenceInterval(
            **{
                **common,
                "unit": AbsenceUnit.HOURS,
                "daily_hours": {date(2026, 3, 16): Decimal("-1")},
            }
        )
    assert negative.value.code == "interval.hours.invalid"


def test_absence_and_projection_hours_are_clamped_and_typed() -> None:
    period = DateRange(date(2026, 3, 16), date(2026, 3, 18))
    half_day = AbsenceInterval(
        id=UUID(int=2),
        employee_id=EMPLOYEE,
        absence_type=AbsenceCode.TIME_OFF,
        period=period,
        unit=AbsenceUnit.HOURS,
        status=AbsenceStatus.ACTIVE,
        daily_hours={date(2026, 3, 16): Decimal("20")},
    )
    full_day = AbsenceInterval(
        id=UUID(int=3),
        employee_id=EMPLOYEE,
        absence_type=AbsenceCode.ANNUAL,
        period=period,
        unit=AbsenceUnit.CALENDAR_DAYS,
        status=AbsenceStatus.COMPLETED,
    )
    projection = ProjectedAbsence(
        employee_id=EMPLOYEE,
        unit=AbsenceUnit.HOURS,
        daily_hours={date(2026, 3, 16): Decimal("2")},
    )

    assert half_day.hours_on(date(2026, 3, 16), Decimal("8")) == Decimal("8")
    assert full_day.hours_on(date(2026, 3, 17), Decimal("8")) == Decimal("8")
    assert projection.hours_on(date(2026, 3, 16), Decimal("4")) == Decimal("2")
    assert projection.hours_on(date(2026, 3, 17), Decimal("4")) == Decimal("0")

    with pytest.raises(InvariantViolation) as scheduled:
        half_day.hours_on(date(2026, 3, 16), "eight")
    assert scheduled.value.code == "interval.scheduled_hours.invalid"


def test_projection_rejects_invalid_hours_and_calendar_projection() -> None:
    with pytest.raises(InvariantViolation) as unit:
        ProjectedAbsence(employee_id=EMPLOYEE, unit="hours")  # type: ignore[arg-type]
    assert unit.value.code == "projection.unit.invalid"

    with pytest.raises(InvariantViolation) as required:
        ProjectedAbsence(employee_id=EMPLOYEE, unit=AbsenceUnit.HOURS)
    assert required.value.code == "projection.daily_hours.required"

    with pytest.raises(InvariantViolation) as unexpected:
        ProjectedAbsence(
            employee_id=EMPLOYEE,
            unit=AbsenceUnit.CALENDAR_DAYS,
            daily_hours={date(2026, 3, 16): Decimal("2")},
        )
    assert unexpected.value.code == "projection.daily_hours.unexpected"

    with pytest.raises(InvariantViolation) as negative:
        ProjectedAbsence(
            employee_id=EMPLOYEE,
            unit=AbsenceUnit.HOURS,
            daily_hours={date(2026, 3, 16): Decimal("-1")},
        )
    assert negative.value.code == "projection.hours.invalid"

    with pytest.raises(InvariantViolation) as invalid_date:
        ProjectedAbsence(
            employee_id=EMPLOYEE,
            unit=AbsenceUnit.HOURS,
            daily_hours={"2026-03-16": Decimal("1")},  # type: ignore[dict-item]
        )
    assert invalid_date.value.code == "projection.date.invalid"


def test_coverage_requirement_rejects_invalid_vocabulary_and_limits() -> None:
    common: dict[str, object] = {
        "id": UUID(int=4),
        "org_unit_id": DOCS,
        "effective_from": date(2026, 1, 1),
    }

    with pytest.raises(InvariantViolation) as applies_on:
        CoverageRequirement(**{**common, "applies_on": "working_days"})  # type: ignore[arg-type]
    assert applies_on.value.code == "coverage.requirement.applies_on.invalid"

    with pytest.raises(InvariantViolation) as severity:
        CoverageRequirement(**{**common, "severity": "hard"})  # type: ignore[arg-type]
    assert severity.value.code == "coverage.requirement.severity.invalid"

    with pytest.raises(InvariantViolation) as role:
        CoverageRequirement(**{**common, "role": " "})
    assert role.value.code == "coverage.requirement.role.invalid"

    with pytest.raises(InvariantViolation) as fte:
        CoverageRequirement(**{**common, "required_fte": "auto"})
    assert fte.value.code == "coverage.requirement.fte.invalid"


def test_coverage_employee_rejects_invalid_path_status_and_contract() -> None:
    schedule = _schedule()
    common: dict[str, object] = {
        "id": EMPLOYEE,
        "org_unit_path": (ORG, DOCS),
        "role": "document_specialist",
        "status": CoverageEmployeeStatus.ACTIVE,
        "contract_starts_on": date(2020, 1, 20),
        "contract_ends_on": None,
        "last_working_day": None,
        "schedule": schedule,
    }

    with pytest.raises(InvariantViolation) as path:
        CoverageEmployee(**{**common, "org_unit_path": ()})
    assert path.value.code == "coverage.employee.path.invalid"

    with pytest.raises(InvariantViolation) as status:
        CoverageEmployee(**{**common, "status": "active"})  # type: ignore[arg-type]
    assert status.value.code == "coverage.employee.status.invalid"

    with pytest.raises(InvariantViolation) as role:
        CoverageEmployee(**{**common, "role": ""})
    assert role.value.code == "coverage.employee.role.invalid"

    with pytest.raises(InvariantViolation) as contract:
        CoverageEmployee(
            **{
                **common,
                "contract_starts_on": date(2026, 4, 1),
                "contract_ends_on": date(2026, 3, 1),
            }
        )
    assert contract.value.code == "coverage.employee.contract_range.invalid"

    with pytest.raises(InvariantViolation) as leaving:
        CoverageEmployee(**{**common, "status": CoverageEmployeeStatus.LEAVING})
    assert leaving.value.code == "coverage.employee.last_working_day.required"


def test_coverage_rejects_a_non_range_period(
    w2_calendar: object,
) -> None:
    from staffloop.domain.availability.calendar import HolidayCalendar

    assert isinstance(w2_calendar, HolidayCalendar)
    with pytest.raises(InvariantViolation) as period:
        compute_coverage(
            period="2026-03-16",  # type: ignore[arg-type]
            requirements=(),
            employees=(),
            absences=(),
            calendar=w2_calendar,
        )
    assert period.value.code == "coverage.period.invalid"


def test_blackout_rejects_invalid_period_reason_and_absence_type() -> None:
    with pytest.raises(InvariantViolation) as period:
        BlackoutPeriod(
            id=UUID(int=6),
            org_unit_id=DOCS,
            starts_on="2026-09-14",  # type: ignore[arg-type]
            ends_on=date(2026, 9, 15),
            absence_types=frozenset({AbsenceCode.ANNUAL}),
            blocks_auto_approve=True,
            allows_exceptions=True,
            reason_code="audit_peak",
        )
    assert period.value.code == "blackout.period.invalid"

    with pytest.raises(InvariantViolation) as reason:
        BlackoutPeriod(
            id=UUID(int=6),
            org_unit_id=DOCS,
            starts_on=date(2026, 9, 14),
            ends_on=date(2026, 9, 15),
            absence_types=frozenset({AbsenceCode.ANNUAL}),
            blocks_auto_approve=True,
            allows_exceptions=True,
            reason_code=" ",
        )
    assert reason.value.code == "blackout.reason.invalid"

    with pytest.raises(InvariantViolation) as absence_type:
        match_blackouts(
            blackouts=(),
            period=DateRange(date(2026, 9, 14), date(2026, 9, 15)),
            absence_type="annual",  # type: ignore[arg-type]
            unit_path=(ORG, DOCS),
        )
    assert absence_type.value.code == "blackout.absence_type.invalid"


def test_conflicts_reject_invalid_inputs() -> None:
    with pytest.raises(InvariantViolation) as code:
        Conflict("INVALID_DURATION")  # type: ignore[arg-type]
    assert code.value.code == "conflict.code.invalid"

    duration = ChargedDuration(
        unit=AbsenceUnit.CALENDAR_DAYS,
        calendar_days=1,
        working_days=1,
        hours=Decimal("8"),
        charged_amount=Decimal("1"),
        holiday_dates=(),
    )
    period = DateRange(date(2026, 3, 16), date(2026, 3, 16))
    common: dict[str, object] = {
        "duration": duration,
        "period": period,
        "absence_type": AbsenceCode.ANNUAL,
        "employee_id": EMPLOYEE,
        "schedule": None,
    }

    with pytest.raises(InvariantViolation) as bad_period:
        classify_conflicts(**{**common, "period": "2026-03-16"})  # type: ignore[arg-type]
    assert bad_period.value.code == "conflict.period.invalid"

    with pytest.raises(InvariantViolation) as bad_type:
        classify_conflicts(**{**common, "absence_type": "annual"})  # type: ignore[arg-type]
    assert bad_type.value.code == "conflict.absence_type.invalid"

    with pytest.raises(InvariantViolation) as balance:
        classify_conflicts(**{**common, "balance_available": "many"})
    assert balance.value.code == "conflict.balance.invalid"

    with pytest.raises(InvariantViolation) as negative_balance:
        classify_conflicts(**{**common, "balance_available": Decimal("-1")})
    assert negative_balance.value.code == "conflict.balance.invalid"

    with pytest.raises(InvariantViolation) as hours:
        classify_conflicts(
            **{
                **common,
                "duration": ChargedDuration(
                    unit=AbsenceUnit.HOURS,
                    calendar_days=1,
                    working_days=1,
                    hours=Decimal("1"),
                    charged_amount=Decimal("1"),
                    holiday_dates=(),
                ),
                "schedule": _schedule(),
                "requested_hours": {date(2026, 3, 16): "many"},
            }
        )
    assert hours.value.code == "conflict.hours.invalid"


def test_sick_overlap_helper_returns_nothing_for_a_non_sick_candidate() -> None:
    annual = AbsenceInterval(
        id=UUID(int=7),
        employee_id=EMPLOYEE,
        absence_type=AbsenceCode.ANNUAL,
        period=DateRange(date(2026, 3, 16), date(2026, 3, 18)),
        unit=AbsenceUnit.CALENDAR_DAYS,
        status=AbsenceStatus.PLANNED,
    )

    assert (
        sick_during_annual_overlaps(
            employee_id=EMPLOYEE,
            period=DateRange(date(2026, 3, 16), date(2026, 3, 18)),
            absence_type=AbsenceCode.ANNUAL,
            absences=(annual,),
        )
        == ()
    )


def test_zero_hours_on_some_days_is_valid_when_the_total_matches(
    w2_calendar: HolidayCalendar,
) -> None:
    conflicts = classify_conflicts(
        duration=ChargedDuration(
            unit=AbsenceUnit.HOURS,
            calendar_days=3,
            working_days=3,
            hours=Decimal("8"),
            charged_amount=Decimal("8"),
            holiday_dates=(),
        ),
        period=DateRange(date(2026, 3, 16), date(2026, 3, 18)),
        absence_type=AbsenceCode.ANNUAL,
        employee_id=EMPLOYEE,
        schedule=_schedule(),
        requested_hours={
            date(2026, 3, 16): Decimal("8"),
            date(2026, 3, 17): Decimal("0"),
            date(2026, 3, 18): Decimal("0"),
        },
        calendar=w2_calendar,
    )

    assert conflicts == ()


def test_schedule_resolution_has_no_match_before_the_effective_range() -> None:
    from staffloop.domain.availability.schedule import resolve_schedule

    with pytest.raises(InvariantViolation) as missing:
        resolve_schedule((_schedule(effective_from=date(2026, 3, 1)),), date(2026, 2, 28))
    assert missing.value.code == "schedule.not_effective"


def test_calendar_rejects_2100_because_easter_support_ends_in_2099() -> None:
    with pytest.raises(InvariantViolation) as raised:
        HolidayCalendar(
            id=CALENDAR_ID,
            country_code="MD",
            year=2100,
            version="future",
            fixed_dates=frozenset(),
        )
    assert raised.value.code == "calendar.year.invalid"


def test_date_range_iteration_handles_date_max() -> None:
    single = DateRange(date.max, date.max)
    pair = DateRange(date.max - timedelta(days=1), date.max)

    assert list(single) == [date.max]
    assert list(pair) == [date.max - timedelta(days=1), date.max]


def test_coverage_rejects_non_date_effective_and_contract_values() -> None:
    with pytest.raises(InvariantViolation) as effective:
        CoverageRequirement(
            id=UUID(int=801),
            org_unit_id=DOCS,
            required_staff=1,
            effective_from="2026-01-01",  # type: ignore[arg-type]
        )
    assert effective.value.code == "coverage.requirement.effective_range.invalid"

    with pytest.raises(InvariantViolation) as contract:
        CoverageEmployee(
            id=EMPLOYEE,
            org_unit_path=(ORG, DOCS),
            role=None,
            status=CoverageEmployeeStatus.ACTIVE,
            contract_starts_on="2026-01-01",  # type: ignore[arg-type]
            contract_ends_on=None,
            last_working_day=None,
            schedule=_schedule(),
        )
    assert contract.value.code == "coverage.employee.contract_range.invalid"


@pytest.mark.parametrize(
    "value",
    [Decimal("NaN"), Decimal("Infinity"), Decimal("-1")],
)
def test_requested_hours_must_be_finite_and_non_negative(
    std_schedule: WorkSchedule, value: Decimal
) -> None:
    with pytest.raises(InvariantViolation) as raised:
        classify_conflicts(
            duration=ChargedDuration(
                unit=AbsenceUnit.HOURS,
                calendar_days=1,
                working_days=1,
                hours=Decimal("1"),
                charged_amount=Decimal("1"),
                holiday_dates=(),
            ),
            period=DateRange(date(2026, 3, 16), date(2026, 3, 16)),
            absence_type=AbsenceCode.ANNUAL,
            employee_id=EMPLOYEE,
            schedule=std_schedule,
            requested_hours={date(2026, 3, 16): value},
        )
    assert raised.value.code == "conflict.hours.invalid"


def test_availability_dtos_reject_non_uuid_identities() -> None:
    period = DateRange(date(2026, 3, 16), date(2026, 3, 18))

    with pytest.raises(InvariantViolation) as interval:
        AbsenceInterval(
            id="not-a-uuid",  # type: ignore[arg-type]
            employee_id=EMPLOYEE,
            absence_type=AbsenceCode.ANNUAL,
            period=period,
            unit=AbsenceUnit.CALENDAR_DAYS,
            status=AbsenceStatus.PLANNED,
        )
    assert interval.value.code == "interval.identity.invalid"

    with pytest.raises(InvariantViolation) as projection:
        ProjectedAbsence(
            employee_id="not-a-uuid",  # type: ignore[arg-type]
            unit=AbsenceUnit.CALENDAR_DAYS,
        )
    assert projection.value.code == "projection.identity.invalid"

    with pytest.raises(InvariantViolation) as requirement:
        CoverageRequirement(
            id="not-a-uuid",  # type: ignore[arg-type]
            org_unit_id=DOCS,
            required_staff=1,
            effective_from=date(2026, 1, 1),
        )
    assert requirement.value.code == "coverage.requirement.identity.invalid"

    with pytest.raises(InvariantViolation) as employee:
        CoverageEmployee(
            id="not-a-uuid",  # type: ignore[arg-type]
            org_unit_path=(ORG, DOCS),
            role=None,
            status=CoverageEmployeeStatus.ACTIVE,
            contract_starts_on=date(2020, 1, 20),
            contract_ends_on=None,
            last_working_day=None,
            schedule=_schedule(),
        )
    assert employee.value.code == "coverage.employee.identity.invalid"

    with pytest.raises(InvariantViolation) as blackout:
        BlackoutPeriod(
            id="not-a-uuid",  # type: ignore[arg-type]
            org_unit_id=DOCS,
            starts_on=date(2026, 9, 14),
            ends_on=date(2026, 9, 15),
            absence_types=frozenset({AbsenceCode.ANNUAL}),
            blocks_auto_approve=True,
            allows_exceptions=True,
            reason_code="audit_peak",
        )
    assert blackout.value.code == "blackout.identity.invalid"
