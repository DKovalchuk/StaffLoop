"""Value objects used by the people and contracts domain."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from decimal import Decimal

import pytest

from staffloop.domain.shared.errors import InvariantViolation
from staffloop.domain.shared.value_objects import DateRange, Fte, Money

pytestmark = pytest.mark.unit


def test_money_is_decimal_and_currency_checked() -> None:
    money = Money(amount=Decimal("1234.50"), currency="MDL")
    assert money.amount == Decimal("1234.50")
    assert money.currency == "MDL"


def test_money_rejects_negative_amount() -> None:
    with pytest.raises(InvariantViolation):
        Money(amount=Decimal("-1"), currency="MDL")


def test_money_rejects_malformed_currency() -> None:
    with pytest.raises(InvariantViolation):
        Money(amount=Decimal("1"), currency="mdl")


def test_money_adds_only_same_currency() -> None:
    total = Money(amount=Decimal("10"), currency="MDL") + Money(
        amount=Decimal("2.5"), currency="MDL"
    )
    assert total.amount == Decimal("12.5")

    with pytest.raises(InvariantViolation):
        Money(amount=Decimal("10"), currency="MDL") + Money(amount=Decimal("2.5"), currency="EUR")


def test_money_rejects_unparseable_and_non_finite_values() -> None:
    with pytest.raises(InvariantViolation):
        Money(amount="not-a-number", currency="MDL")
    with pytest.raises(InvariantViolation):
        Money(amount=Decimal("NaN"), currency="MDL")


def test_fte_accepts_part_time_and_caps_at_one_and_a_half() -> None:
    assert Fte(Decimal("0.5")).value == Decimal("0.5")

    with pytest.raises(InvariantViolation):
        Fte(Decimal("0"))
    with pytest.raises(InvariantViolation):
        Fte(Decimal("1.51"))


# --- DateRange -----------------------------------------------------------------------


def test_date_range_counts_both_end_dates() -> None:
    period = DateRange(date(2026, 3, 16), date(2026, 3, 18))
    assert period.days == 3
    assert list(period) == [date(2026, 3, 16), date(2026, 3, 17), date(2026, 3, 18)]
    assert period.ends_on - period.starts_on == timedelta(days=2)


def test_date_range_rejects_an_inverted_period() -> None:
    with pytest.raises(InvariantViolation) as raised:
        DateRange(date(2026, 3, 18), date(2026, 3, 16))
    assert raised.value.code == "date_range.invalid"


def test_date_range_contains_boundaries_only() -> None:
    period = DateRange(date(2026, 3, 16), date(2026, 3, 18))
    assert period.contains(date(2026, 3, 16))
    assert period.contains(date(2026, 3, 18))
    assert not period.contains(date(2026, 3, 15))
    assert not period.contains(date(2026, 3, 19))


def test_date_range_overlaps_inclusively_but_not_adjacent_periods() -> None:
    period = DateRange(date(2026, 3, 16), date(2026, 3, 18))
    assert period.overlaps(DateRange(date(2026, 3, 18), date(2026, 3, 20)))
    assert not period.overlaps(DateRange(date(2026, 3, 19), date(2026, 3, 20)))
    assert period.overlaps(DateRange(date(2026, 3, 10), date(2026, 3, 16)))


def test_date_range_rejects_datetime_values() -> None:
    with pytest.raises(InvariantViolation) as raised:
        DateRange(datetime(2026, 3, 16, 9, 0), date(2026, 3, 18))  # type: ignore[arg-type]
    assert raised.value.code == "date_range.invalid"
