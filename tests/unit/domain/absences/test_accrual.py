"""Annual accrual calculator (SPEC/15 §14, §19.8)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from staffloop.domain.absences.absence_type import AbsenceUnit
from staffloop.domain.absences.accrual import (
    AnnualAccrual,
    AnnualAccrualRule,
    calculate_annual_accrual,
)
from staffloop.domain.shared.errors import InvariantViolation

pytestmark = pytest.mark.unit

RULE = AnnualAccrualRule(entitlement_days=Decimal("28"))


def _accrue(
    as_of: date,
    *,
    hire_date: date = date(2026, 1, 15),
    rule: AnnualAccrualRule = RULE,
    used: Decimal = Decimal("0"),
    pending: Decimal = Decimal("0"),
    fte: Decimal = Decimal("1"),
) -> AnnualAccrual:
    return calculate_annual_accrual(
        hire_date=hire_date,
        as_of=as_of,
        rule=rule,
        used_days=used,
        pending_days=pending,
        fte=fte,
    )


@pytest.mark.parametrize(
    ("as_of", "months", "accrued", "used", "available", "eligible"),
    [
        (date(2026, 7, 14), 5, Decimal("11.67"), Decimal("0"), Decimal("0"), False),
        (date(2026, 7, 15), 6, Decimal("14.00"), Decimal("0"), Decimal("14.00"), True),
        (date(2026, 8, 15), 7, Decimal("16.33"), Decimal("3"), Decimal("13.33"), True),
        (date(2026, 12, 15), 11, Decimal("25.67"), Decimal("3"), Decimal("22.67"), True),
        (date(2027, 1, 15), 12, Decimal("28.00"), Decimal("3"), Decimal("25.00"), True),
        (date(2027, 2, 15), 13, Decimal("30.33"), Decimal("3"), Decimal("27.33"), True),
        (date(2027, 12, 15), 23, Decimal("53.67"), Decimal("3"), Decimal("50.67"), True),
    ],
)
def test_accrual_matches_the_golden_vectors(
    as_of: date,
    months: int,
    accrued: Decimal,
    used: Decimal,
    available: Decimal,
    eligible: bool,
) -> None:
    result = _accrue(as_of, used=used)

    assert result.completed_months == months
    assert result.accrued_total == accrued
    assert result.available == available
    assert result.first_year_eligible is eligible


def test_the_six_month_gate_bounds_the_available_amount() -> None:
    before = _accrue(date(2026, 7, 14))
    at_gate = _accrue(date(2026, 7, 15))

    assert before.accrued_total == Decimal("11.67")
    assert before.available == Decimal("0")
    assert before.first_year_eligible is False
    assert at_gate.available == Decimal("14.00")
    assert at_gate.first_year_eligible is True


def test_partial_month_does_not_count() -> None:
    assert _accrue(date(2026, 7, 14)).completed_months == 5
    assert _accrue(date(2026, 7, 15)).completed_months == 6


def test_month_end_hire_counts_six_full_months_at_the_end_of_july() -> None:
    result = _accrue(date(2026, 7, 31), hire_date=date(2026, 1, 31))

    assert result.completed_months == 6
    assert result.accrued_total == Decimal("14.00")
    assert result.first_year_eligible is True


def test_january_first_boundary_for_a_july_hire_is_eligible() -> None:
    result = _accrue(date(2027, 1, 1), hire_date=date(2026, 7, 1))

    assert result.completed_months == 6
    assert result.accrued_total == Decimal("14.00")
    assert result.first_year_eligible is True


def test_half_fte_does_not_prorate_by_default() -> None:
    result = _accrue(date(2027, 1, 15), fte=Decimal("0.5"))

    assert result.accrued_total == Decimal("28.00")


def test_prorate_by_fte_multiplies_the_rate_when_enabled() -> None:
    rule = AnnualAccrualRule(entitlement_days=Decimal("28"), prorate_by_fte=True)
    result = _accrue(date(2027, 1, 15), rule=rule, fte=Decimal("0.5"))

    assert result.accrued_total == Decimal("14.00")
    assert result.available == Decimal("14.00")


def test_used_and_pending_days_reduce_the_available_amount() -> None:
    result = _accrue(date(2027, 1, 15), used=Decimal("3"), pending=Decimal("2"))

    assert result.accrued_total == Decimal("28.00")
    assert result.available == Decimal("23.00")


def test_negative_available_is_clamped_at_zero() -> None:
    result = _accrue(date(2027, 1, 15), used=Decimal("30"))

    assert result.accrued_total == Decimal("28.00")
    assert result.available == Decimal("0")


def test_working_day_basis_for_the_2028_fixture() -> None:
    rule = AnnualAccrualRule(
        entitlement_days=Decimal("22"),
        unit=AbsenceUnit.WORKING_DAYS,
    )
    result = _accrue(date(2028, 1, 1), hire_date=date(2027, 7, 1), rule=rule)

    assert result.completed_months == 6
    assert result.accrued_total == Decimal("11.00")
    assert result.unit is AbsenceUnit.WORKING_DAYS


def test_rounding_is_half_up_at_two_places() -> None:
    # 28 * 1 / 12 = 2.333... -> 2.33; the cumulative formula must not sum rounded months.
    assert _accrue(date(2026, 2, 15)).accrued_total == Decimal("2.33")
    assert _accrue(date(2026, 12, 15)).accrued_total == Decimal("25.67")


def test_validation_rejects_an_unknown_unit_negative_used_days_and_early_as_of() -> None:
    with pytest.raises(InvariantViolation) as unit:
        AnnualAccrualRule(entitlement_days=Decimal("28"), unit="weeks")  # type: ignore[arg-type]
    assert unit.value.code == "accrual.unit.invalid"

    with pytest.raises(InvariantViolation) as entitlement:
        AnnualAccrualRule(entitlement_days=Decimal("0"))
    assert entitlement.value.code == "accrual.entitlement.invalid"

    with pytest.raises(InvariantViolation) as used:
        _accrue(date(2027, 1, 15), used=Decimal("-1"))
    assert used.value.code == "accrual.used_days.invalid"

    with pytest.raises(InvariantViolation) as early:
        _accrue(date(2026, 1, 14))
    assert early.value.code == "accrual.as_of_before_hire"


def test_validation_rejects_non_dates_negative_pending_and_text_amounts() -> None:
    with pytest.raises(InvariantViolation) as hire_date:
        calculate_annual_accrual(
            hire_date="2026-01-15",  # type: ignore[arg-type]
            as_of=date(2027, 1, 15),
            rule=RULE,
        )
    assert hire_date.value.code == "accrual.date.invalid"

    with pytest.raises(InvariantViolation) as pending:
        _accrue(date(2027, 1, 15), pending=Decimal("-1"))
    assert pending.value.code == "accrual.pending_days.invalid"

    with pytest.raises(InvariantViolation) as used:
        _accrue(date(2027, 1, 15), used="many")  # type: ignore[arg-type]
    assert used.value.code == "accrual.used_days.invalid"


def test_validation_rejects_invalid_rule_parameters() -> None:
    with pytest.raises(InvariantViolation) as entitlement:
        AnnualAccrualRule(entitlement_days="many")  # type: ignore[arg-type]
    assert entitlement.value.code == "accrual.entitlement.invalid"

    with pytest.raises(InvariantViolation) as first_year_months:
        AnnualAccrualRule(entitlement_days=Decimal("28"), first_year_months=-1)
    assert first_year_months.value.code == "accrual.first_year_months.invalid"


def test_prorate_by_fte_validates_the_fte_value_when_enabled() -> None:
    rule = AnnualAccrualRule(entitlement_days=Decimal("28"), prorate_by_fte=True)

    with pytest.raises(InvariantViolation) as fte:
        _accrue(date(2027, 1, 15), rule=rule, fte=Decimal("1.6"))
    assert fte.value.code == "fte.value.out_of_range"


def test_zero_first_year_months_makes_the_balance_available_immediately() -> None:
    rule = AnnualAccrualRule(entitlement_days=Decimal("28"), first_year_months=0)
    result = _accrue(date(2026, 1, 15), rule=rule)

    assert result.completed_months == 0
    assert result.accrued_total == Decimal("0.00")
    assert result.available == Decimal("0.00")
    assert result.first_year_eligible is True


def test_month_end_hire_uses_the_clamped_target_month_end() -> None:
    full_month = _accrue(date(2026, 2, 28), hire_date=date(2026, 1, 31))
    not_yet = _accrue(date(2026, 2, 27), hire_date=date(2026, 1, 31))
    two_months = _accrue(date(2026, 3, 31), hire_date=date(2026, 1, 31))

    assert full_month.completed_months == 1
    assert full_month.accrued_total == Decimal("2.33")
    assert not_yet.completed_months == 0
    assert two_months.completed_months == 2


def test_2028_working_day_fixture_after_five_reserved_days() -> None:
    rule = AnnualAccrualRule(
        entitlement_days=Decimal("22"),
        unit=AbsenceUnit.WORKING_DAYS,
    )
    result = _accrue(date(2028, 1, 10), hire_date=date(2027, 7, 1), rule=rule, pending=Decimal("5"))

    assert result.completed_months == 6
    assert result.accrued_total == Decimal("11.00")
    assert result.available == Decimal("6.00")
    assert result.first_year_eligible is True
