"""Work schedule patterns, FTE and working-day semantics.

Implements ``SPEC/14_AVAILABILITY.md`` §4: weekly, rotation 2/2 and hourly schedules. The
schedule is a read-only value; schedule changes create a new version with an effective range.
The authoritative FTE is ``employment_contracts.fte``; the value here is the version snapshot
the engine receives.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from enum import StrEnum
from typing import cast
from uuid import UUID

from staffloop.domain.shared.errors import InvariantViolation
from staffloop.domain.shared.value_objects import Fte

BUSINESS_TIMEZONE = "Europe/Chisinau"
_FULL_TIME_WEEKLY_HOURS = Decimal("40")
_HOURS_QUANTUM = Decimal("0.01")
_FTE_QUANTUM = Decimal("0.0001")


class ScheduleKind(StrEnum):
    """Canonical schedule kinds from SPEC/03 ``schedule.kind``."""

    WEEKLY = "weekly"
    ROTATION_2_2 = "rotation_2_2"
    HOURLY = "hourly"


def _decimal(value: object, code: str) -> Decimal:
    try:
        parsed = value if isinstance(value, Decimal) else Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise InvariantViolation(code) from exc
    if not parsed.is_finite():
        raise InvariantViolation(code)
    return parsed


@dataclass(frozen=True, slots=True, kw_only=True)
class WorkSchedule:
    """One version of an employee's working pattern."""

    id: UUID
    code: str
    kind: ScheduleKind
    timezone: str
    effective_from: date
    effective_to: date | None
    weekly_hours: Decimal
    daily_hours: Decimal
    workdays: tuple[int, ...] = ()
    break_minutes: int = 0
    fte: Decimal = Decimal("1")
    rotation_cycle_days: int | None = None
    rotation_on_days: int | None = None
    rotation_anchor_date: date | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.kind, ScheduleKind):
            raise InvariantViolation("schedule.kind.invalid", details={"kind": str(self.kind)})
        if self.timezone != BUSINESS_TIMEZONE:
            raise InvariantViolation(
                "schedule.timezone.invalid", details={"timezone": str(self.timezone)}
            )
        if not isinstance(self.effective_from, date):
            raise InvariantViolation("schedule.effective_range.invalid")
        if self.effective_to is not None and (
            not isinstance(self.effective_to, date) or self.effective_to <= self.effective_from
        ):
            raise InvariantViolation("schedule.effective_range.invalid")
        if not isinstance(self.break_minutes, int) or self.break_minutes < 0:
            raise InvariantViolation("schedule.break_minutes.invalid")
        fte = Fte(self.fte).value
        weekly_hours = _decimal(self.weekly_hours, "schedule.weekly_hours.invalid")
        daily_hours = _decimal(self.daily_hours, "schedule.daily_hours.invalid")
        if weekly_hours <= 0:
            raise InvariantViolation("schedule.weekly_hours.invalid")
        if daily_hours <= 0:
            raise InvariantViolation("schedule.daily_hours.invalid")

        if self.kind in {ScheduleKind.WEEKLY, ScheduleKind.HOURLY}:
            workdays = self._normalise_workdays(self.workdays)
            expected_weekly = _FULL_TIME_WEEKLY_HOURS * fte
            if weekly_hours != expected_weekly:
                raise InvariantViolation(
                    "schedule.weekly_hours.invalid",
                    details={"weekly_hours": str(weekly_hours), "fte": str(fte)},
                )
            expected_daily = (weekly_hours / len(workdays)).quantize(
                _HOURS_QUANTUM, rounding=ROUND_HALF_UP
            )
            if daily_hours.quantize(_HOURS_QUANTUM, rounding=ROUND_HALF_UP) != expected_daily:
                raise InvariantViolation(
                    "schedule.daily_hours.invalid",
                    details={"daily_hours": str(daily_hours), "workdays": len(workdays)},
                )
            object.__setattr__(self, "workdays", workdays)
            object.__setattr__(self, "rotation_cycle_days", None)
            object.__setattr__(self, "rotation_on_days", None)
            object.__setattr__(self, "rotation_anchor_date", None)
        else:
            cycle = self.rotation_cycle_days
            on_days = self.rotation_on_days
            anchor = self.rotation_anchor_date
            if (
                not isinstance(cycle, int)
                or not isinstance(on_days, int)
                or cycle < 2
                or not 0 < on_days < cycle
                or not isinstance(anchor, date)
            ):
                raise InvariantViolation(
                    "schedule.rotation.invalid",
                    details={
                        "cycle": str(cycle),
                        "on_days": str(on_days),
                        "anchor": str(anchor),
                    },
                )
            object.__setattr__(self, "workdays", ())

        object.__setattr__(self, "fte", fte)
        object.__setattr__(self, "weekly_hours", weekly_hours)
        object.__setattr__(self, "daily_hours", daily_hours)

    @staticmethod
    def _normalise_workdays(workdays: Sequence[int]) -> tuple[int, ...]:
        if not workdays or any(
            not isinstance(weekday, int) or not 1 <= weekday <= 7 for weekday in workdays
        ):
            raise InvariantViolation("schedule.workdays.invalid")
        return tuple(sorted(set(workdays)))

    def covers(self, day: date) -> bool:
        """Half-open schedule-version range ``[effective_from, effective_to)``."""
        return self.effective_from <= day and (self.effective_to is None or day < self.effective_to)

    def is_on_duty(self, day: date) -> bool:
        """Rotation 2/2 on-duty rule with floor modulo (dates before the anchor work)."""
        if self.kind is not ScheduleKind.ROTATION_2_2:
            raise InvariantViolation("schedule.rotation.required")
        cycle = cast(int, self.rotation_cycle_days)
        on_days = cast(int, self.rotation_on_days)
        anchor = cast(date, self.rotation_anchor_date)
        cycle_index = (day - anchor).days % cycle
        return cycle_index < on_days

    def is_scheduled_day(self, day: date) -> bool:
        if self.kind is ScheduleKind.ROTATION_2_2:
            return self.is_on_duty(day)
        return day.isoweekday() in self.workdays

    def scheduled_hours_on(self, day: date) -> Decimal:
        """Scheduled hours for the day; zero on a non-scheduled day."""
        return self.daily_hours if self.is_scheduled_day(day) else Decimal("0")

    def presence_fte_on(self, day: date) -> Decimal:
        """Coverage capacity: scheduled hours divided by eight, quantised to four places."""
        return (self.scheduled_hours_on(day) / Decimal(8)).quantize(
            _FTE_QUANTUM, rounding=ROUND_HALF_UP
        )


def resolve_schedule(schedules: Sequence[WorkSchedule], day: date) -> WorkSchedule:
    """Return the single schedule version covering ``day``.

    Zero matches is ``schedule.not_effective``; more than one is a data-integrity error and
    the engine never picks arbitrarily (SPEC/14 §4.5).
    """
    matching = [schedule for schedule in schedules if schedule.covers(day)]
    if not matching:
        raise InvariantViolation("schedule.not_effective", details={"date": day.isoformat()})
    if len(matching) > 1:
        raise InvariantViolation(
            "schedule.ambiguous",
            details={"date": day.isoformat(), "count": len(matching)},
        )
    return matching[0]
