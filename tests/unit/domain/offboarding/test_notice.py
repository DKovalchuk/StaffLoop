"""Notice and last-working-day calculator (SPEC/15 §16, AC-05)."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest

from staffloop.domain.availability.schedule import ScheduleKind, WorkSchedule
from staffloop.domain.offboarding import (
    NoticeEffect,
    NoticeResult,
    NoticeRule,
    NoticeRuleMissing,
    NoticeUnit,
    OffboardingReason,
    PositionKind,
    WithdrawalClosed,
    calculate_notice,
    withdrawal_allowed,
)
from staffloop.infrastructure.availability.calendars import load_holiday_calendar

pytestmark = pytest.mark.unit

LOCAL = ZoneInfo("Europe/Chisinau")
NOW = datetime(2026, 3, 2, 10, 0, tzinfo=LOCAL)
CALENDAR = load_holiday_calendar(2026)
SCHEDULE = WorkSchedule(
    id=uuid4(),
    code="SCH-STD-5-2",
    kind=ScheduleKind.WEEKLY,
    timezone="Europe/Chisinau",
    effective_from=date(2026, 1, 1),
    effective_to=None,
    weekly_hours=Decimal("40"),
    daily_hours=Decimal("8"),
    workdays=(1, 2, 3, 4, 5),
    break_minutes=60,
    fte=Decimal("1"),
)


def rule(
    *,
    code: str = "NR-RESIGNATION-EMPLOYEE",
    effect: NoticeEffect = NoticeEffect.RESIGNATION,
    position_kind: PositionKind | None = PositionKind.EMPLOYEE,
    notice_days: int = 14,
    notice_unit: NoticeUnit = NoticeUnit.CALENDAR_DAYS,
    withdrawal_days: int | None = 7,
    legal_basis: str = "Codul muncii art. 85",
    effective_from: date = date(2026, 1, 1),
    is_active: bool = True,
) -> NoticeRule:
    return NoticeRule(
        code=code,
        effect=effect,
        position_kind=position_kind,
        notice_days=notice_days,
        notice_unit=notice_unit,
        withdrawal_days=withdrawal_days,
        legal_basis=legal_basis,
        effective_from=effective_from,
        is_active=is_active,
    )


RULES = (
    rule(),
    rule(
        code="NR-RESIGNATION-HEAD",
        position_kind=PositionKind.HEAD_OF_UNIT,
        notice_days=1,
        notice_unit=NoticeUnit.CALENDAR_MONTH,
    ),
    rule(
        code="NR-RESIGNATION-DEPUTY",
        position_kind=PositionKind.DEPUTY,
        notice_days=1,
        notice_unit=NoticeUnit.CALENDAR_MONTH,
    ),
    rule(
        code="NR-RESIGNATION-CHIEF-ACCOUNTANT",
        position_kind=PositionKind.CHIEF_ACCOUNTANT,
        notice_days=1,
        notice_unit=NoticeUnit.CALENDAR_MONTH,
    ),
    rule(
        code="NR-PROBATION-FAIL",
        effect=NoticeEffect.PROBATION_FAIL,
        notice_days=0,
        withdrawal_days=None,
        legal_basis="Codul muncii art. 63(2)",
    ),
)


def calculate(
    *,
    submitted_on: date,
    reason: OffboardingReason = OffboardingReason.RESIGNATION,
    position_kind: PositionKind = PositionKind.EMPLOYEE,
    rules: tuple[NoticeRule, ...] = RULES,
    ground: str = "standard",
    requested_last_working_day: date | None = None,
    contract_end_date: date | None = None,
    agreed_last_working_day: date | None = None,
    order_date: date | None = None,
) -> NoticeResult:
    return calculate_notice(
        reason=reason,
        ground=ground,
        submitted_on=submitted_on,
        position_kind=position_kind,
        rules=rules,
        calendars={2026: CALENDAR},
        schedule=SCHEDULE,
        requested_last_working_day=requested_last_working_day,
        contract_end_date=contract_end_date,
        agreed_last_working_day=agreed_last_working_day,
        order_date=order_date,
    )


def test_general_resignation_uses_fourteen_calendar_days() -> None:
    result = calculate(submitted_on=date(2026, 3, 2))

    assert result.rule_code == "NR-RESIGNATION-EMPLOYEE"
    assert result.notice_start == date(2026, 3, 3)
    assert result.last_calendar_day == date(2026, 3, 16)
    assert result.last_working_day == date(2026, 3, 16)
    assert result.notice_days == 14
    assert result.withdrawal_deadline == date(2026, 3, 9)
    assert result.legal_basis == "Codul muncii art. 85"


def test_weekend_notice_end_walks_back_to_friday() -> None:
    result = calculate(submitted_on=date(2026, 3, 7))

    assert result.notice_start == date(2026, 3, 8)
    assert result.last_calendar_day == date(2026, 3, 21)
    assert result.last_working_day == date(2026, 3, 20)


def test_holiday_registration_starts_the_next_day() -> None:
    # SPEC/15 §19.9: submitted on the 2026-03-08 holiday -> notice starts 03-09.
    result = calculate(submitted_on=date(2026, 3, 8))

    assert result.notice_start == date(2026, 3, 9)
    assert result.last_calendar_day == date(2026, 3, 22)
    assert result.last_working_day == date(2026, 3, 20)


def test_head_of_unit_gets_one_calendar_month() -> None:
    result = calculate(
        submitted_on=date(2026, 3, 31),
        position_kind=PositionKind.HEAD_OF_UNIT,
    )

    assert result.rule_code == "NR-RESIGNATION-HEAD"
    assert result.notice_unit is NoticeUnit.CALENDAR_MONTH
    assert result.notice_start == date(2026, 4, 1)
    assert result.last_calendar_day == date(2026, 4, 30)
    assert result.last_working_day == date(2026, 4, 30)
    assert result.notice_days == 30


def test_deputy_month_end_is_clamped() -> None:
    result = calculate(
        submitted_on=date(2026, 1, 30),
        position_kind=PositionKind.DEPUTY,
    )

    assert result.notice_start == date(2026, 1, 31)
    assert result.last_calendar_day == date(2026, 2, 27)
    assert result.last_working_day == date(2026, 2, 27)


def test_probation_failure_has_no_statutory_notice() -> None:
    result = calculate(
        submitted_on=date(2026, 4, 10),
        reason=OffboardingReason.PROBATION_FAIL,
        order_date=date(2026, 4, 10),
    )

    assert result.notice_days == 0
    assert result.notice_start == date(2026, 4, 10)
    assert result.last_working_day == date(2026, 4, 10)
    assert result.withdrawal_deadline is None


def test_fixed_term_end_uses_the_contract_date() -> None:
    result = calculate(
        submitted_on=date(2026, 6, 1),
        reason=OffboardingReason.FIXED_TERM_END,
        contract_end_date=date(2026, 6, 30),
    )

    assert result.notice_days == 0
    assert result.last_working_day == date(2026, 6, 30)


def test_mutual_agreement_uses_the_agreed_date() -> None:
    result = calculate(
        submitted_on=date(2026, 6, 1),
        reason=OffboardingReason.MUTUAL_AGREEMENT,
        agreed_last_working_day=date(2026, 6, 19),
    )

    assert result.notice_days == 0
    assert result.last_working_day == date(2026, 6, 19)


def test_art_85_2_without_a_configured_duration_is_refused() -> None:
    with pytest.raises(NoticeRuleMissing):
        calculate(submitted_on=date(2026, 3, 2), ground="art_85_2")


def test_missing_effective_rule_is_refused_instead_of_guessed() -> None:
    with pytest.raises(NoticeRuleMissing):
        calculate(
            submitted_on=date(2026, 3, 2),
            rules=(rule(effective_from=date(2027, 1, 1)),),
        )


def test_requested_later_last_working_day_is_used_when_it_is_a_working_day() -> None:
    result = calculate(
        submitted_on=date(2026, 3, 2),
        requested_last_working_day=date(2026, 3, 31),
    )

    assert result.last_working_day == date(2026, 3, 31)


def test_requested_last_working_day_before_the_statutory_end_is_refused() -> None:
    with pytest.raises(Exception) as error:
        calculate(
            submitted_on=date(2026, 3, 2),
            requested_last_working_day=date(2026, 3, 10),
        )

    assert getattr(error.value, "code", "") == "offboarding.last_working_day.before_notice"


def test_requested_last_working_day_on_a_weekend_is_refused() -> None:
    with pytest.raises(Exception) as error:
        calculate(
            submitted_on=date(2026, 3, 2),
            requested_last_working_day=date(2026, 3, 28),
        )

    assert getattr(error.value, "code", "") == "offboarding.last_working_day.non_working"


def test_withdrawal_is_closed_after_the_seventh_day() -> None:
    result = calculate(submitted_on=date(2026, 3, 2))

    assert withdrawal_allowed(result, on=date(2026, 3, 9)) is True
    assert withdrawal_allowed(result, on=date(2026, 3, 10)) is False
    with pytest.raises(WithdrawalClosed):
        result.ensure_withdrawable(date(2026, 3, 10))


def test_invalid_notice_rule_rows_are_refused() -> None:
    from staffloop.domain.shared.errors import InvariantViolation

    with pytest.raises(InvariantViolation):
        rule(code=" ")
    with pytest.raises(InvariantViolation):
        NoticeRule(
            code="x",
            effect="resignation",  # type: ignore[arg-type]
            position_kind=PositionKind.EMPLOYEE,
            notice_days=14,
            notice_unit=NoticeUnit.CALENDAR_DAYS,
            effective_from=date(2026, 1, 1),
        )
    with pytest.raises(InvariantViolation):
        NoticeRule(
            code="x",
            effect=NoticeEffect.RESIGNATION,
            position_kind=PositionKind.EMPLOYEE,
            notice_days=14,
            notice_unit="weeks",  # type: ignore[arg-type]
            effective_from=date(2026, 1, 1),
        )
    with pytest.raises(InvariantViolation):
        NoticeRule(
            code="x",
            effect=NoticeEffect.RESIGNATION,
            position_kind="boss",  # type: ignore[arg-type]
            notice_days=14,
            notice_unit=NoticeUnit.CALENDAR_DAYS,
            effective_from=date(2026, 1, 1),
        )
    with pytest.raises(InvariantViolation):
        rule(notice_days=-1)
    with pytest.raises(InvariantViolation):
        rule(withdrawal_days=-1)
    with pytest.raises(InvariantViolation):
        NoticeRule(
            code="x",
            effect=NoticeEffect.RESIGNATION,
            position_kind=PositionKind.EMPLOYEE,
            notice_days=14,
            notice_unit=NoticeUnit.CALENDAR_DAYS,
            effective_from=date(2026, 2, 1),
            effective_to=date(2026, 2, 1),
        )


def test_notice_result_rejects_impossible_ranges_and_windows() -> None:
    from staffloop.domain.shared.errors import InvariantViolation

    with pytest.raises(InvariantViolation):
        NoticeResult(
            rule_code="x",
            notice_days=14,
            notice_start=date(2026, 3, 3),
            last_calendar_day=date(2026, 3, 16),
            last_working_day=date(2026, 3, 17),
            withdrawal_deadline=None,
            legal_basis="x",
            notice_unit=NoticeUnit.CALENDAR_DAYS,
        )
    with pytest.raises(InvariantViolation):
        NoticeResult(
            rule_code="x",
            notice_days=1,
            notice_start=date(2026, 3, 3),
            last_calendar_day=date(2026, 3, 2),
            last_working_day=date(2026, 3, 2),
            withdrawal_deadline=None,
            legal_basis="x",
            notice_unit=NoticeUnit.CALENDAR_DAYS,
        )
    with pytest.raises(InvariantViolation):
        NoticeResult(
            rule_code="x",
            notice_days=-1,
            notice_start=date(2026, 3, 3),
            last_calendar_day=date(2026, 3, 16),
            last_working_day=date(2026, 3, 16),
            withdrawal_deadline=None,
            legal_basis="x",
            notice_unit=NoticeUnit.CALENDAR_DAYS,
        )


def test_working_day_notice_counts_only_scheduled_days() -> None:
    working = rule(
        code="NR-WORKING",
        notice_days=5,
        notice_unit=NoticeUnit.WORKING_DAYS,
        withdrawal_days=7,
    )
    result = calculate(
        submitted_on=date(2026, 6, 15),
        rules=(working,),
    )

    assert result.notice_start == date(2026, 6, 16)
    assert result.last_calendar_day == date(2026, 6, 22)
    assert result.last_working_day == date(2026, 6, 22)


def test_fixed_term_and_mutual_require_their_effective_date() -> None:
    from staffloop.domain.shared.errors import InvariantViolation

    with pytest.raises(InvariantViolation):
        calculate(
            submitted_on=date(2026, 6, 1),
            reason=OffboardingReason.FIXED_TERM_END,
        )
    with pytest.raises(InvariantViolation):
        calculate(
            submitted_on=date(2026, 6, 1),
            reason=OffboardingReason.MUTUAL_AGREEMENT,
        )


def test_invalid_ground_reason_and_position_are_refused() -> None:
    from staffloop.domain.shared.errors import InvariantViolation

    with pytest.raises(InvariantViolation):
        calculate(submitted_on=date(2026, 3, 2), ground="other")
    with pytest.raises(InvariantViolation):
        calculate_notice(
            reason="resignation",  # type: ignore[arg-type]
            ground="standard",
            submitted_on=date(2026, 3, 2),
            position_kind=PositionKind.EMPLOYEE,
            rules=RULES,
            calendars={2026: CALENDAR},
            schedule=SCHEDULE,
        )
    with pytest.raises(InvariantViolation):
        calculate_notice(
            reason=OffboardingReason.RESIGNATION,
            ground="standard",
            submitted_on=date(2026, 3, 2),
            position_kind="boss",  # type: ignore[arg-type]
            rules=RULES,
            calendars={2026: CALENDAR},
            schedule=SCHEDULE,
        )


def test_a_missing_calendar_year_is_a_hard_failure() -> None:
    from staffloop.domain.shared.errors import InvariantViolation

    with pytest.raises(InvariantViolation):
        calculate_notice(
            reason=OffboardingReason.RESIGNATION,
            ground="standard",
            submitted_on=date(2027, 3, 2),
            position_kind=PositionKind.EMPLOYEE,
            rules=RULES,
            calendars={2026: CALENDAR},
            schedule=SCHEDULE,
        )


def test_notice_result_without_a_withdrawal_rule_is_not_withdrawable() -> None:
    result = NoticeResult(
        rule_code="x",
        notice_days=0,
        notice_start=date(2026, 3, 3),
        last_calendar_day=date(2026, 3, 3),
        last_working_day=date(2026, 3, 3),
        withdrawal_deadline=None,
        legal_basis="x",
        notice_unit=NoticeUnit.CALENDAR_DAYS,
    )

    assert withdrawal_allowed(result, on=date(2026, 3, 3)) is False
    with pytest.raises(WithdrawalClosed):
        result.ensure_withdrawable(date(2026, 3, 3))
