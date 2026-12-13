"""Unused-leave compensation calculator (SPEC/15 §17, AC-05)."""

from __future__ import annotations

from decimal import Decimal

import pytest

from staffloop.domain.offboarding import LeaveBucket, unused_leave_days

pytestmark = pytest.mark.unit


def bucket(
    *,
    period_year: int = 2026,
    entitlement: str = "28",
    carried_over: str = "0",
    used: str = "0",
    pending: str = "0",
    adjustment: str = "0",
) -> LeaveBucket:
    return LeaveBucket(
        period_year=period_year,
        entitlement_days=Decimal(entitlement),
        carried_over_days=Decimal(carried_over),
        used_days=Decimal(used),
        pending_days=Decimal(pending),
        adjustment_days=Decimal(adjustment),
    )


def test_all_unused_days_are_compensated_without_a_two_year_cap() -> None:
    days = unused_leave_days(
        [
            bucket(period_year=2022, entitlement="28"),
            bucket(period_year=2023, entitlement="28"),
            bucket(period_year=2024, entitlement="28"),
        ]
    )

    assert days == Decimal("84")


def test_a_negative_bucket_contributes_zero_and_does_not_offset_others() -> None:
    # SPEC/15 §17.4: [5.5, 12.25, -2.0] -> 17.75.
    days = unused_leave_days(
        [
            bucket(entitlement="10", used="4.5"),
            bucket(entitlement="20", used="7.75"),
            bucket(entitlement="2", used="4"),
        ]
    )

    assert days == Decimal("17.75")


def test_pending_days_are_not_compensated() -> None:
    days = unused_leave_days([bucket(entitlement="10", used="2", pending="3")])

    assert days == Decimal("5")


def test_adjustment_days_are_included() -> None:
    days = unused_leave_days([bucket(entitlement="10", adjustment="-2")])

    assert days == Decimal("8")


def test_empty_and_fully_used_buckets_return_zero() -> None:
    assert unused_leave_days([]) == Decimal("0")
    assert unused_leave_days([bucket(entitlement="5", used="5")]) == Decimal("0")


def test_leave_before_termination_is_charged_before_compensation() -> None:
    # SPEC/15 §17.4: 10.5 available before five days of leave with termination -> 5.5.
    days = unused_leave_days([bucket(entitlement="10.5", used="5")])

    assert days == Decimal("5.5")


def test_negative_entitlement_and_non_integral_values_are_rejected() -> None:
    with pytest.raises(Exception) as error:
        LeaveBucket(period_year=2026, entitlement_days=Decimal("-1"))

    assert getattr(error.value, "code", "") == "compensation.entitlement.invalid"


def test_bucket_year_must_be_a_leave_year() -> None:
    with pytest.raises(Exception) as error:
        bucket(period_year=1999)

    assert getattr(error.value, "code", "") == "compensation.period_year.invalid"


def test_invalid_bucket_values_are_refused() -> None:
    from staffloop.domain.shared.errors import InvariantViolation

    with pytest.raises(InvariantViolation):
        LeaveBucket(period_year=1999)
    with pytest.raises(InvariantViolation):
        LeaveBucket(period_year=2026, entitlement_days="not-a-number")  # type: ignore[arg-type]
    with pytest.raises(InvariantViolation):
        LeaveBucket(period_year=2026, carried_over_days=Decimal("-1"))
    with pytest.raises(InvariantViolation):
        LeaveBucket(period_year=2026, used_days=Decimal("-1"))
    with pytest.raises(InvariantViolation):
        LeaveBucket(period_year=2026, pending_days=Decimal("-1"))


def test_unused_leave_days_rejects_a_non_bucket() -> None:
    from staffloop.domain.shared.errors import InvariantViolation

    with pytest.raises(InvariantViolation):
        unused_leave_days([object()])  # type: ignore[list-item]


def test_compensation_rule_effective_dating() -> None:
    from datetime import date

    from staffloop.domain.offboarding.compensation import CompensationRule

    rule = CompensationRule(
        code="CR-UNUSED-LEAVE",
        method="unused_leave",
        rate_basis="none",
        multiplier=Decimal("1"),
        legal_basis="art. 119",
        effective_from=date(2026, 1, 1),
        effective_to=date(2027, 1, 1),
    )
    assert rule.covers(date(2026, 6, 15)) is True
    assert rule.covers(date(2027, 1, 1)) is False
    assert rule.covers(date(2025, 12, 31)) is False


def test_invalid_compensation_rule_values_are_refused() -> None:
    from datetime import date

    from staffloop.domain.offboarding.compensation import CompensationRule
    from staffloop.domain.shared.errors import InvariantViolation

    base = {
        "code": "CR",
        "method": "unused_leave",
        "rate_basis": "none",
        "multiplier": Decimal("1"),
        "effective_from": date(2026, 1, 1),
    }
    with pytest.raises(InvariantViolation):
        CompensationRule(**{**base, "code": " "})  # type: ignore[arg-type]
    with pytest.raises(InvariantViolation):
        CompensationRule(**{**base, "method": "bonus"})  # type: ignore[arg-type]
    with pytest.raises(InvariantViolation):
        CompensationRule(**{**base, "rate_basis": "monthly"})  # type: ignore[arg-type]
    with pytest.raises(InvariantViolation):
        CompensationRule(**{**base, "multiplier": Decimal("-1")})  # type: ignore[arg-type]
    with pytest.raises(InvariantViolation):
        CompensationRule(
            **{
                **base,
                "effective_to": date(2026, 1, 1),
            }  # type: ignore[arg-type]
        )
