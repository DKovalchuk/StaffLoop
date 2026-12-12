"""Value objects used by the people and contracts domain."""

from __future__ import annotations

from decimal import Decimal

import pytest

from staffloop.domain.shared.errors import InvariantViolation
from staffloop.domain.shared.value_objects import Fte, Money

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
