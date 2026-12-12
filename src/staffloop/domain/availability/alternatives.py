"""Alternative-window generation and deterministic ranking (SPEC/14 §9, AC-03).

When a request routes to a human, the manager receives at most three ranked suggestions.
Every suggestion satisfies the same hard constraints as a valid request (no overlap, working
start day, schedule, balance, strict blackout, coverage, notice, leave-year and duration) and
is never an approval. The ranking is the total order fixed by SPEC/14 §9.5 and AC-03, not a
weighted score, so the result is reproducible and explainable.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import date, timedelta
from decimal import Decimal
from enum import StrEnum
from uuid import UUID

from staffloop.domain.absences.absence_type import AbsenceCode, AbsenceUnit
from staffloop.domain.availability.blackout import BlackoutPeriod, match_blackouts
from staffloop.domain.availability.calendar import HolidayCalendar
from staffloop.domain.availability.coverage import (
    CoverageEmployee,
    CoverageRequirement,
    CoverageSeverity,
    compute_coverage,
)
from staffloop.domain.availability.duration import calculate_duration
from staffloop.domain.availability.intervals import (
    AbsenceInterval,
    ProjectedAbsence,
)
from staffloop.domain.availability.schedule import WorkSchedule
from staffloop.domain.shared.errors import InvariantViolation
from staffloop.domain.shared.value_objects import DateRange

ALTERNATIVES_POLICY = "same_weekday_start,strict_blackout,slack_then_distance"
MAX_ALTERNATIVES = 3
DEFAULT_SEARCH_DAYS = 90
NO_VALID_ALTERNATIVE = "NO_VALID_ALTERNATIVE"


class NoticeUnit(StrEnum):
    CALENDAR_DAYS = "calendar_days"
    WORKING_DAYS = "working_days"


@dataclass(frozen=True, slots=True)
class AlternativeOptions:
    today: date
    search_days: int = DEFAULT_SEARCH_DAYS
    same_weekday_start: bool = True
    strict_blackout: bool = True
    include_past: bool = False
    same_leave_year: bool = True
    max_results: int = MAX_ALTERNATIVES
    require_equal_charge: bool = True

    def __post_init__(self) -> None:
        if self.search_days < 0:
            raise InvariantViolation("alternatives.search_days.invalid")
        if not 1 <= self.max_results <= MAX_ALTERNATIVES:
            raise InvariantViolation("alternatives.max_results.invalid")


@dataclass(frozen=True, slots=True)
class AlternativeRequest:
    employee_id: UUID
    absence_type: AbsenceCode
    starts_on: date
    ends_on: date
    charged_unit: AbsenceUnit
    charged_amount: Decimal
    balance_available: Decimal | None = None

    def __post_init__(self) -> None:
        if self.ends_on < self.starts_on:
            raise InvariantViolation("alternatives.request_range.invalid")
        if not self.charged_amount.is_finite() or self.charged_amount <= 0:
            raise InvariantViolation("alternatives.charge.invalid")
        if self.balance_available is not None and self.balance_available < 0:
            raise InvariantViolation("alternatives.balance.invalid")


@dataclass(frozen=True, slots=True)
class AlternativeContext:
    request: AlternativeRequest
    schedule: WorkSchedule
    calendar: HolidayCalendar
    options: AlternativeOptions
    coverage_requirements: Sequence[CoverageRequirement] = ()
    coverage_employees: Sequence[CoverageEmployee] = ()
    existing_absences: Sequence[AbsenceInterval] = ()
    blackouts: Sequence[BlackoutPeriod] = ()
    unit_path: tuple[UUID, ...] = ()
    notice_days: int = 0
    notice_unit: NoticeUnit = NoticeUnit.CALENDAR_DAYS
    first_year_eligible: bool = True
    split_plan_valid: bool = True
    reason_code: str = "COVERAGE_CONFLICT"


@dataclass(frozen=True, slots=True)
class AlternativeWindow:
    alternative_id: str
    start_on: date
    end_on: date
    charged_amount: Decimal
    charged_unit: AbsenceUnit
    coverage_slack: int
    balance_impact: Decimal
    distance_days: int
    rank: int
    reason_code: str
    shortened: bool = False

    def to_payload(self) -> dict[str, object]:
        payload: dict[str, object] = {
            "alternative_id": self.alternative_id,
            "start_on": self.start_on.isoformat(),
            "end_on": self.end_on.isoformat(),
            "charged_amount": _decimal_text(self.charged_amount),
            "charged_unit": self.charged_unit.value,
            "coverage_slack": self.coverage_slack,
            "balance_impact": _decimal_text(self.balance_impact),
            "distance_days": self.distance_days,
            "rank": self.rank,
            "reason_code": self.reason_code,
        }
        if self.shortened:
            payload["shortened"] = True
        return payload


@dataclass(frozen=True, slots=True)
class AlternativesResult:
    items: tuple[AlternativeWindow, ...] = ()
    complete: bool = False
    reason_code: str | None = None
    policy: str = ALTERNATIVES_POLICY

    def to_payload(self) -> dict[str, object]:
        payload: dict[str, object] = {
            "policy": self.policy,
            "complete": self.complete,
            "items": [item.to_payload() for item in self.items],
        }
        if self.reason_code is not None:
            payload["reason_code"] = self.reason_code
        return payload


def generate_alternatives(context: AlternativeContext) -> AlternativesResult:
    """Generate at most ``max_results`` valid, ranked windows for the original request."""
    if not context.first_year_eligible or not context.split_plan_valid:
        return AlternativesResult(complete=False, reason_code=NO_VALID_ALTERNATIVE)

    request = context.request
    span_days = (request.ends_on - request.starts_on).days
    shortened = (
        request.balance_available is not None and request.balance_available < request.charged_amount
    )
    max_charge = (
        min(request.charged_amount, request.balance_available)
        if request.balance_available is not None
        else request.charged_amount
    )
    if shortened and max_charge < 1:
        return AlternativesResult(complete=False, reason_code=NO_VALID_ALTERNATIVE)

    first_start = request.ends_on + timedelta(days=1)
    if not context.options.include_past:
        first_start = max(first_start, context.options.today)
    last_start = request.starts_on + timedelta(days=context.options.search_days)

    candidates: list[AlternativeWindow] = []
    start = first_start
    while start <= last_start:
        if (
            context.options.same_weekday_start
            and start.isoweekday() != request.starts_on.isoweekday()
        ):
            start += timedelta(days=1)
            continue
        window = _evaluate_start(
            context,
            start=start,
            span_days=span_days,
            shortened=shortened,
            max_charge=max_charge,
        )
        if window is not None:
            candidates.append(window)
        start += timedelta(days=1)

    if not candidates:
        return AlternativesResult(complete=False, reason_code=NO_VALID_ALTERNATIVE)

    return AlternativesResult(
        items=rank_alternatives(
            candidates,
            request_start=request.starts_on,
            max_results=context.options.max_results,
        ),
        complete=len(candidates) >= context.options.max_results,
        reason_code=None,
    )


def rank_alternatives(
    candidates: Sequence[AlternativeWindow],
    *,
    request_start: date,
    max_results: int = MAX_ALTERNATIVES,
) -> tuple[AlternativeWindow, ...]:
    """Apply the AC-03 total order and assign ranks 1..N."""
    ordered = sorted(candidates, key=lambda item: _ranking_key(item, request_start))
    return tuple(replace(item, rank=rank) for rank, item in enumerate(ordered[:max_results], 1))


def _evaluate_start(
    context: AlternativeContext,
    *,
    start: date,
    span_days: int,
    shortened: bool,
    max_charge: Decimal,
) -> AlternativeWindow | None:
    request = context.request
    if (
        context.options.same_leave_year
        and request.absence_type is AbsenceCode.ANNUAL
        and start.year != request.starts_on.year
    ):
        return None
    if not context.schedule.covers(start):
        return None

    candidate_span = span_days
    while candidate_span >= 0:
        end = start + timedelta(days=candidate_span)
        if not context.schedule.covers(end):
            return None
        period = DateRange(start, end)
        try:
            context.calendar.guard_scope(period)
            if not context.calendar.is_working_day(start, context.schedule):
                return None
            duration = calculate_duration(
                period, request.charged_unit, context.schedule, context.calendar
            )
        except InvariantViolation:
            if shortened and candidate_span > 0:
                candidate_span -= 1
                continue
            return None
        charge = duration.charged_amount
        if shortened:
            if 0 < charge <= max_charge:
                break
            if candidate_span == 0:
                return None
            candidate_span -= 1
            continue
        if context.options.require_equal_charge and charge != request.charged_amount:
            return None
        break
    else:  # pragma: no cover - the loop always breaks or returns
        return None

    if request.balance_available is not None and charge > request.balance_available:
        return None
    if _overlaps_requester_absence(context, period):
        return None
    if _notice_shortfall(context, start):
        return None
    if (
        context.options.strict_blackout
        and match_blackouts(
            blackouts=context.blackouts,
            period=period,
            absence_type=request.absence_type,
            unit_path=context.unit_path,
        ).active
    ):
        return None
    slack = _coverage_slack(context, period)
    if slack is None:
        return None
    return AlternativeWindow(
        alternative_id=f"ALT-{start:%Y%m%d}",
        start_on=start,
        end_on=end,
        charged_amount=charge,
        charged_unit=request.charged_unit,
        coverage_slack=slack,
        balance_impact=charge,
        distance_days=abs((start - request.starts_on).days),
        rank=0,
        reason_code="BALANCE_INSUFFICIENT" if shortened else context.reason_code,
        shortened=shortened,
    )


def _overlaps_requester_absence(context: AlternativeContext, period: DateRange) -> bool:
    requester = context.request.employee_id
    return any(
        interval.employee_id == requester and interval.counts and interval.overlaps(period)
        for interval in context.existing_absences
    )


def _notice_shortfall(context: AlternativeContext, start: date) -> bool:
    if context.notice_days <= 0:
        return False
    if start <= context.options.today:
        given = 0
    elif context.notice_unit is NoticeUnit.CALENDAR_DAYS:
        given = (start - context.options.today).days
    else:
        given = _working_days_between(
            context.options.today, start, context.schedule, context.calendar
        )
    return given < context.notice_days


def _working_days_between(
    start: date,
    end: date,
    schedule: WorkSchedule,
    calendar: HolidayCalendar,
) -> int:
    count = 0
    day = start
    while day < end:
        if day.year == calendar.year and calendar.is_working_day(day, schedule):
            count += 1
        day += timedelta(days=1)
    return count


def _coverage_slack(context: AlternativeContext, period: DateRange) -> int | None:
    if not context.coverage_requirements:
        return 0
    try:
        result = compute_coverage(
            period=period,
            requirements=context.coverage_requirements,
            employees=context.coverage_employees,
            absences=context.existing_absences,
            calendar=context.calendar,
            candidate=ProjectedAbsence(
                employee_id=context.request.employee_id,
                unit=context.request.charged_unit,
                period=period,
            ),
        )
    except InvariantViolation:
        return None
    if not result.ok:
        return None
    required = [
        check
        for check in result.checks
        if check.required and check.severity is CoverageSeverity.HARD
    ]
    if not required:
        return 0
    return min(check.present_staff - check.required_staff for check in required)


def _ranking_key(item: AlternativeWindow, request_start: date) -> tuple[object, ...]:
    # SPEC/14 §9.5: slack desc, balance asc, distance asc, same weekday, start, end, id.
    same_weekday = 0 if item.start_on.isoweekday() == request_start.isoweekday() else 1
    return (
        -item.coverage_slack,
        item.balance_impact,
        item.distance_days,
        same_weekday,
        item.start_on,
        item.end_on,
        item.alternative_id,
    )


def _decimal_text(value: Decimal) -> str:
    integral = value.to_integral_value()
    text = format(integral, "f") if value == integral else format(value.normalize(), "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return "0" if text in {"", "-0"} else text
