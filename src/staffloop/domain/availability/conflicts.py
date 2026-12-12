"""Availability conflict classification (SPEC/14 §6.2–§6.4).

The engine returns stable conflict codes with canonical severities and never decides
approval. Same-employee overlap is a domain validation failure; coverage and blackout are
soft routing signals; a missing document is a gate.

T04 emits the availability-owned subset: invalid duration, schedule not effective/capacity,
overlap, balance, coverage and blackout. Validity keeps its lower-dotted `leave.*` reasons and
owns `FIRST_YEAR_GATE`, `SPLIT_PART`, `UNPAID_OVER_LIMIT` and `MATERNITY_VARIANT`; T05/T06 map
those, plus `NOTICE_SHORTFALL`, `RETROACTIVE` and `DOCUMENT_MISSING`, at the policy boundary.
`INVALID_RANGE`, `SCHEDULE_AMBIGUOUS` and `CALENDAR_CONFLICT` are typed domain errors before a
`Conflict` can be constructed.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, InvalidOperation
from enum import StrEnum
from types import MappingProxyType
from uuid import UUID

from staffloop.domain.absences.absence_type import AbsenceCode, AbsenceUnit
from staffloop.domain.availability.blackout import BlackoutResult
from staffloop.domain.availability.calendar import HolidayCalendar
from staffloop.domain.availability.coverage import CoverageResult
from staffloop.domain.availability.duration import ChargedDuration
from staffloop.domain.availability.intervals import AbsenceInterval
from staffloop.domain.availability.schedule import WorkSchedule
from staffloop.domain.shared.errors import InvariantViolation
from staffloop.domain.shared.value_objects import DateRange


class ConflictSeverity(StrEnum):
    HARD = "hard"
    SOFT = "soft"
    GATE = "gate"

    @property
    def rank(self) -> int:
        return _SEVERITY_RANK[self]


class ConflictCode(StrEnum):
    INVALID_RANGE = "INVALID_RANGE"
    INVALID_DURATION = "INVALID_DURATION"
    OVERLAP_EXISTING_ABSENCE = "OVERLAP_EXISTING_ABSENCE"
    SCHEDULE_NOT_EFFECTIVE = "SCHEDULE_NOT_EFFECTIVE"
    SCHEDULE_CAPACITY = "SCHEDULE_CAPACITY"
    BALANCE_SHORTFALL = "BALANCE_SHORTFALL"
    FIRST_YEAR_GATE = "FIRST_YEAR_GATE"
    SPLIT_PART = "SPLIT_PART"
    UNPAID_OVER_LIMIT = "UNPAID_OVER_LIMIT"
    MATERNITY_VARIANT = "MATERNITY_VARIANT"
    COVERAGE_SHORTFALL = "COVERAGE_SHORTFALL"
    BLACKOUT = "BLACKOUT"
    NOTICE_SHORTFALL = "NOTICE_SHORTFALL"
    RETROACTIVE = "RETROACTIVE"
    DOCUMENT_MISSING = "DOCUMENT_MISSING"


_SEVERITY_RANK = {
    ConflictSeverity.HARD: 0,
    ConflictSeverity.SOFT: 1,
    ConflictSeverity.GATE: 2,
}

_SEVERITY_BY_CODE: Mapping[ConflictCode, ConflictSeverity] = MappingProxyType(
    {
        ConflictCode.INVALID_RANGE: ConflictSeverity.HARD,
        ConflictCode.INVALID_DURATION: ConflictSeverity.HARD,
        ConflictCode.OVERLAP_EXISTING_ABSENCE: ConflictSeverity.HARD,
        ConflictCode.SCHEDULE_NOT_EFFECTIVE: ConflictSeverity.HARD,
        ConflictCode.SCHEDULE_CAPACITY: ConflictSeverity.HARD,
        ConflictCode.BALANCE_SHORTFALL: ConflictSeverity.HARD,
        ConflictCode.FIRST_YEAR_GATE: ConflictSeverity.HARD,
        ConflictCode.SPLIT_PART: ConflictSeverity.HARD,
        ConflictCode.UNPAID_OVER_LIMIT: ConflictSeverity.HARD,
        ConflictCode.MATERNITY_VARIANT: ConflictSeverity.HARD,
        ConflictCode.COVERAGE_SHORTFALL: ConflictSeverity.SOFT,
        ConflictCode.BLACKOUT: ConflictSeverity.SOFT,
        ConflictCode.NOTICE_SHORTFALL: ConflictSeverity.SOFT,
        ConflictCode.RETROACTIVE: ConflictSeverity.SOFT,
        ConflictCode.DOCUMENT_MISSING: ConflictSeverity.GATE,
    }
)

_CONFLICT_ORDER: tuple[ConflictCode, ...] = (
    ConflictCode.INVALID_RANGE,
    ConflictCode.INVALID_DURATION,
    ConflictCode.SCHEDULE_NOT_EFFECTIVE,
    ConflictCode.SCHEDULE_CAPACITY,
    ConflictCode.OVERLAP_EXISTING_ABSENCE,
    ConflictCode.BALANCE_SHORTFALL,
    ConflictCode.FIRST_YEAR_GATE,
    ConflictCode.SPLIT_PART,
    ConflictCode.UNPAID_OVER_LIMIT,
    ConflictCode.MATERNITY_VARIANT,
    ConflictCode.COVERAGE_SHORTFALL,
    ConflictCode.BLACKOUT,
    ConflictCode.NOTICE_SHORTFALL,
    ConflictCode.RETROACTIVE,
    ConflictCode.DOCUMENT_MISSING,
)


@dataclass(frozen=True, slots=True)
class Conflict:
    code: ConflictCode
    details: Mapping[str, object] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not isinstance(self.code, ConflictCode):
            raise InvariantViolation("conflict.code.invalid")
        object.__setattr__(self, "details", MappingProxyType(dict(self.details)))

    @property
    def severity(self) -> ConflictSeverity:
        return _SEVERITY_BY_CODE[self.code]

    @property
    def sort_key(self) -> tuple[int, int]:
        return self.severity.rank, _CONFLICT_ORDER.index(self.code)


def _balance_decimal(value: object) -> Decimal:
    try:
        parsed = value if isinstance(value, Decimal) else Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise InvariantViolation("conflict.balance.invalid") from exc
    if not parsed.is_finite() or parsed < 0:
        raise InvariantViolation("conflict.balance.invalid")
    return parsed


def _is_sick_annual_pair(candidate: AbsenceCode, existing: AbsenceCode) -> bool:
    """Only a sick candidate may overlap an annual absence (SPEC/14 §6.4)."""
    return candidate is AbsenceCode.SICK and existing is AbsenceCode.ANNUAL


def find_conflicting_overlaps(
    *,
    employee_id: UUID,
    period: DateRange,
    absence_type: AbsenceCode,
    absences: Sequence[AbsenceInterval],
) -> tuple[AbsenceInterval, ...]:
    """Overlapping contributing absences, excluding the sick-over-annual edge case."""
    return tuple(
        sorted(
            (
                absence
                for absence in absences
                if absence.employee_id == employee_id
                and absence.counts
                and absence.period.overlaps(period)
                and not _is_sick_annual_pair(absence_type, absence.absence_type)
            ),
            key=lambda absence: str(absence.id),
        )
    )


def sick_during_annual_overlaps(
    *,
    employee_id: UUID,
    period: DateRange,
    absence_type: AbsenceCode,
    absences: Sequence[AbsenceInterval],
) -> tuple[AbsenceInterval, ...]:
    """Annual absences covered by a sick candidate; the caller restores the annual charge."""
    if absence_type is not AbsenceCode.SICK:
        return ()
    return tuple(
        sorted(
            (
                absence
                for absence in absences
                if absence.employee_id == employee_id
                and absence.absence_type is AbsenceCode.ANNUAL
                and absence.counts
                and absence.period.overlaps(period)
            ),
            key=lambda absence: str(absence.id),
        )
    )


def _requested_hours_value(requested_hours: Mapping[date, Decimal], day: date) -> Decimal:
    try:
        requested = Decimal(str(requested_hours[day]))
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise InvariantViolation(
            "conflict.hours.invalid", details={"date": day.isoformat()}
        ) from exc
    if not requested.is_finite() or requested < 0:
        raise InvariantViolation("conflict.hours.invalid", details={"date": day.isoformat()})
    return requested


def _validate_requested_hours(
    *,
    period: DateRange,
    requested_hours: Mapping[date, Decimal] | None,
    duration: ChargedDuration,
) -> None:
    if duration.unit is not AbsenceUnit.HOURS:
        return
    if requested_hours is None:
        return
    if set(requested_hours) != set(period):
        raise InvariantViolation(
            "conflict.hours.invalid",
            details={"reason": "requested_hours_must_cover_the_period"},
        )
    total = sum(
        (_requested_hours_value(requested_hours, day) for day in period),
        Decimal("0"),
    )
    if total != duration.charged_amount:
        raise InvariantViolation(
            "conflict.hours.invalid",
            details={"reason": "requested_hours_total_mismatch"},
        )


def _schedule_conflicts(
    *,
    schedule: WorkSchedule | None,
    calendar: HolidayCalendar | None,
    period: DateRange,
    unit: AbsenceUnit,
    employee_id: UUID,
    existing_absences: Sequence[AbsenceInterval],
    requested_hours: Mapping[date, Decimal] | None,
) -> list[Conflict]:
    if schedule is None:
        return [
            Conflict(
                ConflictCode.SCHEDULE_NOT_EFFECTIVE,
                {"reason": "no_schedule_version"},
            )
        ]
    uncovered = next((day for day in period if not schedule.covers(day)), None)
    if uncovered is not None:
        return [
            Conflict(
                ConflictCode.SCHEDULE_NOT_EFFECTIVE,
                {"date": uncovered.isoformat(), "reason": "range_not_covered"},
            )
        ]
    if unit is not AbsenceUnit.HOURS:
        return []
    if requested_hours is None:
        return [
            Conflict(
                ConflictCode.SCHEDULE_CAPACITY,
                {"reason": "daily_hours_missing"},
            )
        ]

    for day in period:
        requested = _requested_hours_value(requested_hours, day)
        if requested == 0:
            continue
        scheduled = schedule.scheduled_hours_on(day)
        if scheduled == 0 and calendar is not None and day in calendar.working_day_overrides:
            scheduled = schedule.daily_hours
        other_absent = sum(
            (
                absence.hours_on(day, scheduled)
                for absence in existing_absences
                if absence.employee_id == employee_id
            ),
            Decimal("0"),
        )
        available = max(Decimal("0"), scheduled - other_absent)
        if requested > available:
            return [
                Conflict(
                    ConflictCode.SCHEDULE_CAPACITY,
                    {
                        "date": day.isoformat(),
                        "requested_hours": str(requested),
                        "available_hours": str(available),
                    },
                )
            ]
    return []


def classify_conflicts(
    *,
    duration: ChargedDuration,
    period: DateRange,
    absence_type: AbsenceCode,
    employee_id: UUID,
    schedule: WorkSchedule | None,
    existing_absences: Sequence[AbsenceInterval] = (),
    balance_available: Decimal | None = None,
    coverage: CoverageResult | None = None,
    blackout: BlackoutResult | None = None,
    requested_hours: Mapping[date, Decimal] | None = None,
    calendar: HolidayCalendar | None = None,
) -> tuple[Conflict, ...]:
    """Classify the availability-owned conflicts for one candidate request."""
    if not isinstance(period, DateRange):
        raise InvariantViolation("conflict.period.invalid")
    if calendar is not None:
        calendar.guard_scope(period)
    if not isinstance(absence_type, AbsenceCode):
        raise InvariantViolation("conflict.absence_type.invalid")

    conflicts: list[Conflict] = []
    _validate_requested_hours(period=period, requested_hours=requested_hours, duration=duration)
    if duration.unit is AbsenceUnit.HOURS and calendar is None:
        raise InvariantViolation(
            "conflict.calendar_required",
            details={"reason": "hours_capacity_needs_working_day_overrides"},
        )
    if not duration.charged_amount.is_finite() or duration.charged_amount <= 0:
        conflicts.append(
            Conflict(
                ConflictCode.INVALID_DURATION,
                {"unit": duration.unit.value, "charged": str(duration.charged_amount)},
            )
        )

    conflicts.extend(
        _schedule_conflicts(
            schedule=schedule,
            calendar=calendar,
            period=period,
            unit=duration.unit,
            employee_id=employee_id,
            existing_absences=existing_absences,
            requested_hours=requested_hours,
        )
    )

    overlaps = find_conflicting_overlaps(
        employee_id=employee_id,
        period=period,
        absence_type=absence_type,
        absences=existing_absences,
    )
    if overlaps:
        conflicts.append(
            Conflict(
                ConflictCode.OVERLAP_EXISTING_ABSENCE,
                {
                    "absence_ids": tuple(str(absence.id) for absence in overlaps),
                },
            )
        )

    if balance_available is not None:
        balance = _balance_decimal(balance_available)
        if duration.charged_amount > balance:
            conflicts.append(
                Conflict(
                    ConflictCode.BALANCE_SHORTFALL,
                    {
                        "requested": str(duration.charged_amount),
                        "available": str(balance),
                        "shortfall": str(duration.charged_amount - balance),
                    },
                )
            )

    if coverage is not None and not coverage.ok:
        conflicts.append(
            Conflict(
                ConflictCode.COVERAGE_SHORTFALL,
                {
                    "required_staff": coverage.required_staff,
                    "present_staff": coverage.present_staff,
                    "shortfall": coverage.shortfall,
                    "affected_units": tuple(str(unit) for unit in coverage.affected_units),
                },
            )
        )

    if blackout is not None and blackout.active:
        conflicts.append(
            Conflict(
                ConflictCode.BLACKOUT,
                {
                    "ids": tuple(str(blackout_id) for blackout_id in blackout.ids),
                    "blocks_auto_approve": blackout.blocks_auto_approve,
                    "allows_exception": blackout.allows_exception,
                },
            )
        )

    return tuple(sorted(conflicts, key=lambda conflict: conflict.sort_key))
