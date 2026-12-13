"""Notice, last-working-day and withdrawal calculator (SPEC/15 §16, AC-05).

The calculator is pure: rules, calendar and schedule are passed in. It refuses to invent an
art. 85(2) reduced duration and returns a typed ``notice_rule_missing`` instead. The
last-calendar-day default is the Tier-0 engineering convention
``start_next_day_inclusive`` from ``SPEC/03_POLICIES.yaml``; it is marked ``verify: true``
in the policy data and is not a legal claim.
"""

from __future__ import annotations

import calendar as calendar_module
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Final

from staffloop.domain.availability.calendar import HolidayCalendar
from staffloop.domain.availability.schedule import WorkSchedule
from staffloop.domain.offboarding.enums import (
    NoticeEffect,
    NoticeUnit,
    OffboardingReason,
    PositionKind,
)
from staffloop.domain.shared.errors import DomainError, InvariantViolation

_MAX_WALK_BACK_DAYS: Final = 14


class NoticeRuleMissing(DomainError):
    """No configured rule covers the request; the engine never guesses a duration."""

    code = "notice_rule_missing"


class WithdrawalClosed(DomainError):
    """The art. 85 seven-day withdrawal window has closed."""

    code = "withdrawal_closed"


def add_months(value: date, months: int) -> date:
    """Calendar-month addition clamped to the last valid day of the target month."""
    total = value.month - 1 + months
    year = value.year + total // 12
    month = total % 12 + 1
    day = min(value.day, calendar_module.monthrange(year, month)[1])
    return date(year, month, day)


@dataclass(frozen=True, slots=True)
class NoticeRule:
    """One effective-dated ``notice_rules`` row."""

    code: str
    effect: NoticeEffect
    position_kind: PositionKind | None
    notice_days: int
    notice_unit: NoticeUnit
    effective_from: date
    withdrawal_days: int | None = None
    legal_basis: str | None = None
    effective_to: date | None = None
    is_active: bool = True

    def __post_init__(self) -> None:
        if not self.code.strip():
            raise InvariantViolation("notice.rule.code.empty")
        if not isinstance(self.effect, NoticeEffect):
            raise InvariantViolation("notice.rule.effect.invalid")
        if not isinstance(self.notice_unit, NoticeUnit):
            raise InvariantViolation("notice.rule.unit.invalid")
        if self.position_kind is not None and not isinstance(self.position_kind, PositionKind):
            raise InvariantViolation("notice.rule.position_kind.invalid")
        if not isinstance(self.notice_days, int) or self.notice_days < 0:
            raise InvariantViolation("notice.rule.days.invalid")
        if self.withdrawal_days is not None and (
            not isinstance(self.withdrawal_days, int) or self.withdrawal_days < 0
        ):
            raise InvariantViolation("notice.rule.withdrawal_days.invalid")
        if self.effective_to is not None and self.effective_to <= self.effective_from:
            raise InvariantViolation("notice.rule.effective_range.invalid")
        if self.effective_from.year < 2000 or self.effective_from.year > 2100:
            raise InvariantViolation("notice.rule.effective_range.invalid")

    def covers(self, on_date: date) -> bool:
        return (
            self.is_active
            and self.effective_from <= on_date
            and (self.effective_to is None or on_date < self.effective_to)
        )


@dataclass(frozen=True, slots=True)
class NoticeResult:
    """The computed notice terms; ``warning`` fields are frozen for the audit record."""

    rule_code: str
    notice_days: int
    notice_start: date
    last_calendar_day: date
    last_working_day: date
    withdrawal_deadline: date | None
    legal_basis: str
    notice_unit: NoticeUnit
    configured_notice_days: int | None = None

    def __post_init__(self) -> None:
        if self.last_working_day > self.last_calendar_day:
            raise InvariantViolation("notice.result.last_working_day.after_calendar_end")
        if self.notice_start > self.last_calendar_day:
            raise InvariantViolation("notice.result.notice_start.after_calendar_end")
        if self.notice_days < 0:
            raise InvariantViolation("notice.result.days.invalid")

    def withdraw_allowed(self, *, on: date) -> bool:
        return self.withdrawal_deadline is not None and on <= self.withdrawal_deadline

    def ensure_withdrawable(self, on: date) -> None:
        if not self.withdraw_allowed(on=on):
            raise WithdrawalClosed(
                "withdrawal_closed",
                details={
                    "deadline": (
                        self.withdrawal_deadline.isoformat()
                        if self.withdrawal_deadline is not None
                        else None
                    ),
                    "on": on.isoformat(),
                },
            )


def withdrawal_allowed(result: NoticeResult, *, on: date) -> bool:
    """Whether the resignation may be withdrawn on the supplied business date."""
    return result.withdraw_allowed(on=on)


def calculate_notice(
    *,
    reason: OffboardingReason,
    ground: str,
    submitted_on: date,
    position_kind: PositionKind,
    rules: Sequence[NoticeRule],
    calendars: Mapping[int, HolidayCalendar],
    schedule: WorkSchedule,
    requested_last_working_day: date | None = None,
    contract_end_date: date | None = None,
    agreed_last_working_day: date | None = None,
    order_date: date | None = None,
) -> NoticeResult:
    """Compute notice start, last calendar day, last working day and withdrawal deadline."""
    _require_date(submitted_on, "submitted_on")
    if not isinstance(reason, OffboardingReason):
        raise InvariantViolation("offboarding.reason.invalid")
    if not isinstance(position_kind, PositionKind):
        raise InvariantViolation("offboarding.position_kind.invalid")
    if ground not in {"standard", "art_85_2"}:
        raise InvariantViolation("offboarding.ground.invalid")
    if ground == "art_85_2":
        raise NoticeRuleMissing(
            "notice_rule_missing",
            details={"scope": "art_85_2", "reason": "reduced terms are not enumerated"},
        )

    if reason in {OffboardingReason.PROBATION_FAIL, OffboardingReason.DISMISSAL}:
        rule = _select_rule(
            rules=rules,
            effect=NoticeEffect.PROBATION_FAIL,
            position_kind=position_kind,
            on_date=order_date or submitted_on,
            required=False,
        )
        base_day = order_date or submitted_on
        last_working = _walk_back(base_day, calendars=calendars, schedule=schedule)
        return NoticeResult(
            rule_code=rule.code if rule is not None else reason.value,
            notice_days=0,
            notice_start=base_day,
            last_calendar_day=base_day,
            last_working_day=last_working,
            withdrawal_deadline=None,
            legal_basis=(
                rule.legal_basis
                if rule is not None and rule.legal_basis
                else "no statutory notice asserted"
            ),
            notice_unit=rule.notice_unit if rule is not None else NoticeUnit.CALENDAR_DAYS,
            configured_notice_days=0,
        )

    if reason is OffboardingReason.FIXED_TERM_END:
        if contract_end_date is None:
            raise InvariantViolation("offboarding.contract_end.required")
        base_day = contract_end_date
        return _zero_notice_result(
            base_day=base_day,
            calendars=calendars,
            schedule=schedule,
            rule_code="fixed_term_end",
            legal_basis="contract end date; no statutory notice asserted",
        )

    if reason is OffboardingReason.MUTUAL_AGREEMENT:
        if agreed_last_working_day is None:
            raise InvariantViolation("offboarding.agreed_last_working_day.required")
        base_day = agreed_last_working_day
        return _zero_notice_result(
            base_day=base_day,
            calendars=calendars,
            schedule=schedule,
            rule_code="mutual_agreement",
            legal_basis="mutual agreement; no statutory notice asserted",
        )

    rule = _select_rule(
        rules=rules,
        effect=NoticeEffect.RESIGNATION,
        position_kind=position_kind,
        on_date=submitted_on,
        required=True,
    )
    assert rule is not None  # narrowed by required=True
    notice_start = submitted_on + timedelta(days=1)
    last_calendar_day = _notice_end(
        notice_start,
        days=rule.notice_days,
        unit=rule.notice_unit,
        calendars=calendars,
        schedule=schedule,
    )
    last_working_day = _walk_back(last_calendar_day, calendars=calendars, schedule=schedule)
    configured_days = rule.notice_days
    withdrawal_deadline = (
        submitted_on + timedelta(days=rule.withdrawal_days)
        if rule.withdrawal_days is not None
        else None
    )

    if requested_last_working_day is not None:
        _require_date(requested_last_working_day, "requested_last_working_day")
        if requested_last_working_day < last_working_day:
            raise InvariantViolation(
                "offboarding.last_working_day.before_notice",
                details={
                    "requested": requested_last_working_day.isoformat(),
                    "statutory": last_working_day.isoformat(),
                },
            )
        if not _is_working_day(requested_last_working_day, calendars=calendars, schedule=schedule):
            raise InvariantViolation(
                "offboarding.last_working_day.non_working",
                details={"date": requested_last_working_day.isoformat()},
            )
        last_working_day = requested_last_working_day
        last_calendar_day = requested_last_working_day

    notice_days = (last_calendar_day - notice_start).days + 1
    if requested_last_working_day is not None:
        notice_days = (last_working_day - notice_start).days + 1
    return NoticeResult(
        rule_code=rule.code,
        notice_days=max(0, notice_days),
        notice_start=notice_start,
        last_calendar_day=last_calendar_day,
        last_working_day=last_working_day,
        withdrawal_deadline=withdrawal_deadline,
        legal_basis=rule.legal_basis or "Codul muncii art. 85",
        notice_unit=rule.notice_unit,
        configured_notice_days=configured_days,
    )


def _zero_notice_result(
    *,
    base_day: date,
    calendars: Mapping[int, HolidayCalendar],
    schedule: WorkSchedule,
    rule_code: str,
    legal_basis: str,
) -> NoticeResult:
    return NoticeResult(
        rule_code=rule_code,
        notice_days=0,
        notice_start=base_day,
        last_calendar_day=base_day,
        last_working_day=_walk_back(base_day, calendars=calendars, schedule=schedule),
        withdrawal_deadline=None,
        legal_basis=legal_basis,
        notice_unit=NoticeUnit.CALENDAR_DAYS,
        configured_notice_days=0,
    )


def _select_rule(
    *,
    rules: Sequence[NoticeRule],
    effect: NoticeEffect,
    position_kind: PositionKind,
    on_date: date,
    required: bool,
) -> NoticeRule | None:
    eligible = [rule for rule in rules if rule.effect is effect and rule.covers(on_date)]
    exact = [rule for rule in eligible if rule.position_kind is position_kind]
    generic = [rule for rule in eligible if rule.position_kind is None]
    candidates = exact or generic
    if not candidates:
        if required:
            raise NoticeRuleMissing(
                "notice_rule_missing",
                details={
                    "effect": effect.value,
                    "position_kind": position_kind.value,
                    "on_date": on_date.isoformat(),
                },
            )
        return None
    return max(candidates, key=lambda rule: rule.effective_from)


def _notice_end(
    start: date,
    *,
    days: int,
    unit: NoticeUnit,
    calendars: Mapping[int, HolidayCalendar],
    schedule: WorkSchedule,
) -> date:
    if days == 0:
        return start
    if unit is NoticeUnit.CALENDAR_DAYS:
        return start + timedelta(days=days - 1)
    if unit is NoticeUnit.CALENDAR_MONTH:
        return add_months(start, days) - timedelta(days=1)
    current = start
    remaining = days
    while True:
        if _is_working_day(current, calendars=calendars, schedule=schedule):
            remaining -= 1
            if remaining == 0:
                return current
        current += timedelta(days=1)


def _is_working_day(
    day: date,
    *,
    calendars: Mapping[int, HolidayCalendar],
    schedule: WorkSchedule,
) -> bool:
    holiday_calendar = calendars.get(day.year)
    if holiday_calendar is None:
        raise InvariantViolation(
            "calendar.config.missing",
            details={"year": day.year},
        )
    return holiday_calendar.is_working_day(day, schedule)


def _walk_back(
    day: date,
    *,
    calendars: Mapping[int, HolidayCalendar],
    schedule: WorkSchedule,
) -> date:
    current = day
    for _ in range(_MAX_WALK_BACK_DAYS + 1):
        if _is_working_day(current, calendars=calendars, schedule=schedule):
            return current
        current -= timedelta(days=1)
    raise InvariantViolation(
        "calendar.working_day.not_found",
        details={"from": day.isoformat()},
    )


def _require_date(value: object, field: str) -> None:
    if not isinstance(value, date) or isinstance(value, datetime):
        raise InvariantViolation(
            "offboarding.date.invalid",
            details={"field": field},
        )
