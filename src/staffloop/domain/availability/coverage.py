"""Coverage computation for an organisation subtree and role (SPEC/14 §7).

The engine is pure: it receives the population, absences, requirements and the candidate
projection, and returns per-day checks plus the summary facts the policy engine consumes.
Holidays are not required days unless the requirement says so; a holiday still appears in the
detail with ``required = false``.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from enum import StrEnum
from uuid import UUID

from staffloop.domain.availability.calendar import HolidayCalendar
from staffloop.domain.availability.intervals import AbsenceInterval, ProjectedAbsence
from staffloop.domain.availability.schedule import WorkSchedule
from staffloop.domain.shared.errors import InvariantViolation
from staffloop.domain.shared.value_objects import DateRange

_FTE_QUANTUM = Decimal("0.0001")
_MONDAY_TO_FRIDAY = (1, 2, 3, 4, 5)
_ALL_WEEKDAYS = (1, 2, 3, 4, 5, 6, 7)


class CoverageSeverity(StrEnum):
    HARD = "hard"
    SOFT = "soft"


class CoverageAppliesOn(StrEnum):
    WORKING_DAYS = "working_days"
    ALL_DAYS = "all_days"


class CoverageEmployeeStatus(StrEnum):
    """Read-model mirror of the employee lifecycle status.

    The availability engine consumes a projection, not the People aggregate; the mapper maps
    ``EmployeeStatus`` to these values at the read port, so the domain dependency rule holds.
    """

    ACTIVE = "active"
    LEAVING = "leaving"
    ON_LEAVE = "on_leave"
    TERMINATED = "terminated"
    ALUMNI = "alumni"


def _decimal(value: object, code: str) -> Decimal:
    try:
        parsed = value if isinstance(value, Decimal) else Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise InvariantViolation(code) from exc
    if not parsed.is_finite():
        raise InvariantViolation(code)
    return parsed


@dataclass(frozen=True, slots=True, kw_only=True)
class CoverageRequirement:
    """One normalised requirement row (canonical ``coverage_requirements``)."""

    id: UUID
    org_unit_id: UUID
    role: str | None = None
    required_staff: int = 0
    required_fte: Decimal = Decimal("0")
    applies_on: CoverageAppliesOn = CoverageAppliesOn.WORKING_DAYS
    days_of_week: tuple[int, ...] | None = ()
    includes_holidays: bool = False
    severity: CoverageSeverity = CoverageSeverity.HARD
    effective_from: date
    effective_to: date | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.id, UUID) or not isinstance(self.org_unit_id, UUID):
            raise InvariantViolation("coverage.requirement.identity.invalid")
        if not isinstance(self.applies_on, CoverageAppliesOn):
            raise InvariantViolation("coverage.requirement.applies_on.invalid")
        if not isinstance(self.severity, CoverageSeverity):
            raise InvariantViolation("coverage.requirement.severity.invalid")
        if not isinstance(self.required_staff, int) or self.required_staff < 0:
            raise InvariantViolation("coverage.requirement.staff.invalid")
        required_fte = _decimal(self.required_fte, "coverage.requirement.fte.invalid")
        if required_fte < 0:
            raise InvariantViolation("coverage.requirement.fte.invalid")
        if self.role is not None and (not isinstance(self.role, str) or not self.role.strip()):
            raise InvariantViolation("coverage.requirement.role.invalid")
        if not isinstance(self.effective_from, date):
            raise InvariantViolation("coverage.requirement.effective_range.invalid")
        if self.effective_to is not None and (
            not isinstance(self.effective_to, date) or self.effective_to <= self.effective_from
        ):
            raise InvariantViolation("coverage.requirement.effective_range.invalid")
        weekdays = tuple(sorted(set(self.days_of_week or ())))
        if any(not isinstance(weekday, int) or not 1 <= weekday <= 7 for weekday in weekdays):
            raise InvariantViolation("coverage.requirement.days.invalid")

        object.__setattr__(self, "required_fte", required_fte)
        object.__setattr__(self, "days_of_week", weekdays)

    def is_effective(self, day: date) -> bool:
        return self.effective_from <= day and (self.effective_to is None or day < self.effective_to)

    def required_on(self, day: date, calendar: HolidayCalendar) -> bool:
        """True when this requirement needs coverage on ``day``."""
        if not self.is_effective(day):
            return False
        if day in calendar.working_day_overrides and not self.days_of_week:
            return True
        if not self.includes_holidays and calendar.is_non_working(day):
            return False
        weekdays = self.days_of_week
        if not weekdays:
            weekdays = (
                _MONDAY_TO_FRIDAY
                if self.applies_on is CoverageAppliesOn.WORKING_DAYS
                else _ALL_WEEKDAYS
            )
        return day.isoweekday() in weekdays


@dataclass(frozen=True, slots=True, kw_only=True)
class CoverageEmployee:
    """The population input for coverage; no PII beyond opaque ids and the role."""

    id: UUID
    org_unit_path: tuple[UUID, ...]
    role: str | None
    status: CoverageEmployeeStatus
    contract_starts_on: date
    contract_ends_on: date | None
    last_working_day: date | None
    schedule: WorkSchedule

    def __post_init__(self) -> None:
        if not isinstance(self.id, UUID):
            raise InvariantViolation("coverage.employee.identity.invalid")
        path = tuple(self.org_unit_path)
        if not path or any(not isinstance(unit_id, UUID) for unit_id in path):
            raise InvariantViolation("coverage.employee.path.invalid")
        if not isinstance(self.status, CoverageEmployeeStatus):
            raise InvariantViolation("coverage.employee.status.invalid")
        if self.role is not None and (not isinstance(self.role, str) or not self.role.strip()):
            raise InvariantViolation("coverage.employee.role.invalid")
        if not isinstance(self.contract_starts_on, date):
            raise InvariantViolation("coverage.employee.contract_range.invalid")
        if self.contract_ends_on is not None and (
            not isinstance(self.contract_ends_on, date)
            or self.contract_ends_on < self.contract_starts_on
        ):
            raise InvariantViolation("coverage.employee.contract_range.invalid")
        if self.last_working_day is not None and not isinstance(self.last_working_day, date):
            raise InvariantViolation("coverage.employee.last_working_day.invalid")
        if self.status is CoverageEmployeeStatus.LEAVING and self.last_working_day is None:
            raise InvariantViolation("coverage.employee.last_working_day.required")
        object.__setattr__(self, "org_unit_path", path)

    def contract_covers(self, day: date) -> bool:
        return self.contract_starts_on <= day and (
            self.contract_ends_on is None or day <= self.contract_ends_on
        )

    def counted_on(self, day: date) -> bool:
        if not self.contract_covers(day):
            return False
        if self.status is CoverageEmployeeStatus.ACTIVE:
            return True
        if self.status is CoverageEmployeeStatus.LEAVING:
            return self.last_working_day is not None and day <= self.last_working_day
        return False

    def in_scope(self, requirement: CoverageRequirement, day: date) -> bool:
        if requirement.role is not None and requirement.role != self.role:
            return False
        if requirement.org_unit_id not in self.org_unit_path:
            return False
        return self.counted_on(day)

    def scheduled_hours_on(self, day: date) -> Decimal:
        if not self.schedule.covers(day):
            return Decimal("0")
        return self.schedule.scheduled_hours_on(day)


@dataclass(frozen=True, slots=True)
class CoverageCheck:
    """One requirement × one date."""

    requirement_id: UUID
    org_unit_id: UUID
    severity: CoverageSeverity
    day: date
    required: bool
    required_staff: int
    required_fte: Decimal
    present_staff: int
    present_fte: Decimal
    shortfall_staff: int
    shortfall_fte: Decimal
    ok: bool


@dataclass(frozen=True, slots=True)
class CoverageResult:
    """Summary facts (``coverage.*``) and the per-day detail for audit/UI."""

    requirement_configured: bool
    ok: bool
    required_staff: int
    present_staff: int
    shortfall: int
    required_fte: Decimal
    present_fte: Decimal
    shortfall_fte: Decimal
    affected_units: tuple[UUID, ...]
    checks: tuple[CoverageCheck, ...]
    soft_alerts: tuple[CoverageCheck, ...]


def compute_coverage(
    *,
    period: DateRange,
    requirements: Sequence[CoverageRequirement],
    employees: Sequence[CoverageEmployee],
    absences: Sequence[AbsenceInterval],
    calendar: HolidayCalendar,
    candidate: ProjectedAbsence | None = None,
) -> CoverageResult:
    """Evaluate every applicable requirement on every date of ``period``."""
    if not isinstance(period, DateRange):
        raise InvariantViolation("coverage.period.invalid")
    calendar.guard_scope(period)

    ordered_requirements = sorted(requirements, key=lambda requirement: str(requirement.id))
    ordered_employees = sorted(employees, key=lambda employee: str(employee.id))
    applicable = [
        requirement
        for requirement in ordered_requirements
        if any(requirement.is_effective(day) for day in period)
    ]

    checks: list[CoverageCheck] = []
    for requirement in applicable:
        for day in period:
            if not requirement.is_effective(day):
                continue
            required = requirement.required_on(day, calendar)
            present_staff = 0
            present_fte = Decimal("0")
            for employee in ordered_employees:
                if not employee.in_scope(requirement, day):
                    continue
                if not employee.schedule.covers(day):
                    if required:
                        raise InvariantViolation(
                            "schedule.not_effective",
                            details={
                                "employee_id": str(employee.id),
                                "date": day.isoformat(),
                            },
                        )
                    continue
                if not (
                    calendar.is_working_day(day, employee.schedule)
                    or requirement.applies_on is CoverageAppliesOn.ALL_DAYS
                ):
                    continue
                scheduled = employee.scheduled_hours_on(day)
                if scheduled <= 0 and day in calendar.working_day_overrides:
                    # A transferred working Saturday is a working day even for a weekly
                    # pattern: the override supplies the day's scheduled hours.
                    scheduled = employee.schedule.daily_hours
                if scheduled <= 0:
                    continue
                absent = sum(
                    (
                        absence.hours_on(day, scheduled)
                        for absence in absences
                        if absence.employee_id == employee.id
                    ),
                    Decimal("0"),
                )
                projected = (
                    candidate.hours_on(day, scheduled)
                    if candidate is not None and candidate.employee_id == employee.id
                    else Decimal("0")
                )
                remaining = max(Decimal("0"), scheduled - absent - projected)
                if remaining > 0:
                    present_staff += 1
                present_fte += remaining / Decimal("8")
            present_fte = present_fte.quantize(_FTE_QUANTUM, rounding=ROUND_HALF_UP)
            if required:
                shortfall_staff = (
                    max(0, requirement.required_staff - present_staff)
                    if requirement.required_staff
                    else 0
                )
                shortfall_fte = (
                    max(Decimal("0"), requirement.required_fte - present_fte)
                    if requirement.required_fte
                    else Decimal("0")
                )
            else:
                shortfall_staff = 0
                shortfall_fte = Decimal("0")
            checks.append(
                CoverageCheck(
                    requirement_id=requirement.id,
                    org_unit_id=requirement.org_unit_id,
                    severity=requirement.severity,
                    day=day,
                    required=required,
                    required_staff=requirement.required_staff,
                    required_fte=requirement.required_fte,
                    present_staff=present_staff,
                    present_fte=present_fte,
                    shortfall_staff=shortfall_staff,
                    shortfall_fte=shortfall_fte.quantize(_FTE_QUANTUM, rounding=ROUND_HALF_UP),
                    ok=shortfall_staff == 0 and shortfall_fte == 0,
                )
            )

    hard_checks = [
        check for check in checks if check.severity is CoverageSeverity.HARD and check.required
    ]
    soft_checks = [
        check for check in checks if check.severity is CoverageSeverity.SOFT and check.required
    ]
    hard_requirements = [
        requirement for requirement in applicable if requirement.severity is CoverageSeverity.HARD
    ]

    return CoverageResult(
        requirement_configured=bool(applicable),
        ok=all(check.ok for check in hard_checks),
        required_staff=max(
            (requirement.required_staff for requirement in hard_requirements), default=0
        ),
        present_staff=min((check.present_staff for check in hard_checks), default=0),
        shortfall=max((check.shortfall_staff for check in hard_checks), default=0),
        required_fte=max(
            (requirement.required_fte for requirement in hard_requirements),
            default=Decimal("0"),
        ),
        present_fte=min((check.present_fte for check in hard_checks), default=Decimal("0")),
        shortfall_fte=max((check.shortfall_fte for check in hard_checks), default=Decimal("0")),
        affected_units=tuple(
            sorted(
                {check.org_unit_id for check in hard_checks if check.required and not check.ok},
                key=str,
            )
        ),
        checks=tuple(checks),
        soft_alerts=tuple(check for check in soft_checks if not check.ok),
    )
