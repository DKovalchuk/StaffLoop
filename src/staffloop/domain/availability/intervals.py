"""Absence and projected-absence intervals for coverage and conflict arithmetic.

Implements ``SPEC/14_AVAILABILITY.md`` §3.6 and §6.1. Only ``planned``, ``active`` and
``completed`` absences count; ``cancelled`` never counts. Pending requests are not absences
and enter the engine only as the candidate projection.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
from types import MappingProxyType
from typing import cast
from uuid import UUID

from staffloop.domain.absences.absence import AbsenceStatus
from staffloop.domain.absences.absence_type import AbsenceCode, AbsenceUnit
from staffloop.domain.shared.errors import InvariantViolation
from staffloop.domain.shared.value_objects import DateRange

CONTRIBUTING_STATUSES = frozenset(
    {AbsenceStatus.PLANNED, AbsenceStatus.ACTIVE, AbsenceStatus.COMPLETED}
)


def _decimal(value: object, code: str) -> Decimal:
    try:
        parsed = value if isinstance(value, Decimal) else Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise InvariantViolation(code) from exc
    if not parsed.is_finite():
        raise InvariantViolation(code)
    return parsed


def _normalise_daily_hours(
    daily_hours: Mapping[date, Decimal],
    period: DateRange | None,
    *,
    require_inside_period: bool,
    error_prefix: str,
) -> Mapping[date, Decimal]:
    normalized: dict[date, Decimal] = {}
    for day, hours in daily_hours.items():
        if not isinstance(day, date):
            raise InvariantViolation(f"{error_prefix}.date.invalid")
        if require_inside_period and period is not None and not period.contains(day):
            raise InvariantViolation(
                f"{error_prefix}.date.outside_period", details={"date": day.isoformat()}
            )
        value = _decimal(hours, f"{error_prefix}.hours.invalid")
        if value < 0:
            raise InvariantViolation(
                f"{error_prefix}.hours.invalid", details={"date": day.isoformat()}
            )
        normalized[day] = value
    return MappingProxyType(normalized)


@dataclass(frozen=True, slots=True, kw_only=True)
class AbsenceInterval:
    """One existing absence, reduced to the fields the availability engine needs."""

    id: UUID
    employee_id: UUID
    absence_type: AbsenceCode
    period: DateRange
    unit: AbsenceUnit
    status: AbsenceStatus
    daily_hours: Mapping[date, Decimal] | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.id, UUID) or not isinstance(self.employee_id, UUID):
            raise InvariantViolation("interval.identity.invalid")
        if not isinstance(self.absence_type, AbsenceCode):
            raise InvariantViolation("interval.absence_type.invalid")
        if not isinstance(self.unit, AbsenceUnit):
            raise InvariantViolation("interval.unit.invalid")
        if not isinstance(self.status, AbsenceStatus):
            raise InvariantViolation("interval.status.invalid")
        if not isinstance(self.period, DateRange):
            raise InvariantViolation("interval.period.invalid")
        if self.unit is AbsenceUnit.HOURS:
            if self.daily_hours is None:
                raise InvariantViolation("interval.daily_hours.required")
            object.__setattr__(
                self,
                "daily_hours",
                _normalise_daily_hours(
                    self.daily_hours,
                    self.period,
                    require_inside_period=True,
                    error_prefix="interval",
                ),
            )
        elif self.daily_hours is not None:
            raise InvariantViolation("interval.daily_hours.unexpected")

    @property
    def counts(self) -> bool:
        return self.status in CONTRIBUTING_STATUSES

    def overlaps(self, period: DateRange) -> bool:
        return self.period.overlaps(period)

    def hours_on(self, day: date, scheduled_hours: object) -> Decimal:
        """Absent hours on ``day``, clamped to the scheduled hours of that day."""
        if not self.counts or not self.period.contains(day):
            return Decimal("0")
        scheduled = _decimal(scheduled_hours, "interval.scheduled_hours.invalid")
        if self.unit is AbsenceUnit.HOURS:
            hours = cast(Mapping[date, Decimal], self.daily_hours)
            requested = hours.get(day, Decimal("0"))
            return min(requested, scheduled)
        return scheduled


@dataclass(frozen=True, slots=True, kw_only=True)
class ProjectedAbsence:
    """The candidate request, projected over the requester for coverage (§7.4).

    ``period`` is the request range, which may be narrower than the coverage evaluation
    period. When it is set, the projection only removes the requester on request dates.
    """

    employee_id: UUID
    unit: AbsenceUnit
    daily_hours: Mapping[date, Decimal] | None = None
    period: DateRange | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.employee_id, UUID):
            raise InvariantViolation("projection.identity.invalid")
        if not isinstance(self.unit, AbsenceUnit):
            raise InvariantViolation("projection.unit.invalid")
        if self.period is not None and not isinstance(self.period, DateRange):
            raise InvariantViolation("projection.period.invalid")
        if self.unit is AbsenceUnit.HOURS:
            if self.daily_hours is None:
                raise InvariantViolation("projection.daily_hours.required")
            object.__setattr__(
                self,
                "daily_hours",
                _normalise_daily_hours(
                    self.daily_hours,
                    None,
                    require_inside_period=False,
                    error_prefix="projection",
                ),
            )
        elif self.daily_hours is not None:
            raise InvariantViolation("projection.daily_hours.unexpected")

    def hours_on(self, day: date, scheduled_hours: object) -> Decimal:
        if self.period is not None and not self.period.contains(day):
            return Decimal("0")
        scheduled = _decimal(scheduled_hours, "projection.scheduled_hours.invalid")
        if self.unit is not AbsenceUnit.HOURS:
            return scheduled
        hours = cast(Mapping[date, Decimal], self.daily_hours)
        return min(hours.get(day, Decimal("0")), scheduled)
