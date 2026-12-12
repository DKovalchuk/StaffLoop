"""Charged duration: calendar days, working days and hours (SPEC/14 §5.4, §12.3).

The result is a value object. It reports every basis and the holiday dates so a policy trace
or the UI can explain the charge without recomputing it.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from staffloop.domain.absences.absence_type import AbsenceUnit
from staffloop.domain.availability.calendar import HolidayCalendar
from staffloop.domain.availability.schedule import WorkSchedule
from staffloop.domain.shared.errors import InvariantViolation
from staffloop.domain.shared.value_objects import DateRange


@dataclass(frozen=True, slots=True)
class ChargedDuration:
    """Inclusive-range duration under one accounting unit."""

    unit: AbsenceUnit
    calendar_days: int
    working_days: int
    hours: Decimal
    charged_amount: Decimal
    holiday_dates: tuple[date, ...]

    def __post_init__(self) -> None:
        if not isinstance(self.unit, AbsenceUnit):
            raise InvariantViolation("duration.unit.invalid")
        if self.calendar_days < 0 or self.working_days < 0:
            raise InvariantViolation("duration.days.invalid")
        if not self.hours.is_finite() or self.hours < 0:
            raise InvariantViolation("duration.hours.invalid")
        if not self.charged_amount.is_finite() or self.charged_amount < 0:
            raise InvariantViolation("duration.charge.invalid")


def calculate_duration(
    period: DateRange,
    unit: AbsenceUnit,
    schedule: WorkSchedule,
    calendar: HolidayCalendar,
) -> ChargedDuration:
    """Compute all duration bases for an inclusive range.

    A working day for the schedule is a day that is not a non-working holiday and is on duty
    for the pattern (``weekly``/``hourly`` weekday set or the rotation cycle). Hours are the
    sum of scheduled hours on those days; breaks are part of the work window, not a deduction
    from the day's scheduled hours (the 2026 standard day is eight paid hours).
    """
    if not isinstance(unit, AbsenceUnit):
        raise InvariantViolation("duration.unit.invalid", details={"unit": str(unit)})
    calendar.guard_scope(period)
    for day in period:
        if not schedule.covers(day):
            raise InvariantViolation(
                "schedule.not_effective",
                details={"date": day.isoformat()},
            )

    holiday_dates = calendar.holiday_dates(period)
    working_days = sum(1 for day in period if calendar.is_working_day(day, schedule))

    def paid_hours_on(day: date) -> Decimal:
        hours = schedule.scheduled_hours_on(day)
        if hours == 0 and day in calendar.working_day_overrides:
            hours = schedule.daily_hours
        return hours

    hours = sum(
        (paid_hours_on(day) for day in period if calendar.is_working_day(day, schedule)),
        Decimal("0"),
    )
    calendar_days = period.days

    if unit is AbsenceUnit.CALENDAR_DAYS:
        charged = Decimal(calendar_days - len(holiday_dates))
    elif unit is AbsenceUnit.WORKING_DAYS:
        charged = Decimal(working_days)
    else:
        charged = hours

    return ChargedDuration(
        unit=unit,
        calendar_days=calendar_days,
        working_days=working_days,
        hours=hours,
        charged_amount=charged,
        holiday_dates=holiday_dates,
    )
