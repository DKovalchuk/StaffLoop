"""Small immutable value objects shared by the domain.

Only value objects with a real user are added here (YAGNI). Money and FTE are used by the
people/contracts aggregate; DateRange and Days arrive with the absence engine.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal

from staffloop.domain.shared.errors import InvariantViolation

_CURRENCY = re.compile(r"^[A-Z]{3}$")


def _decimal(value: Decimal | int | str, code: str) -> Decimal:
    try:
        result = value if isinstance(value, Decimal) else Decimal(str(value))
    except Exception as error:  # noqa: BLE001 - normalize the parse failure
        raise InvariantViolation(code) from error
    if not result.is_finite():
        raise InvariantViolation(code)
    return result


@dataclass(frozen=True, slots=True)
class Money:
    """Decimal amount with an explicit ISO-4217 currency."""

    amount: Decimal
    currency: str = "MDL"

    def __post_init__(self) -> None:
        amount = _decimal(self.amount, "money.amount.invalid")
        if amount < 0:
            raise InvariantViolation("money.amount.negative")
        if not _CURRENCY.match(self.currency):
            raise InvariantViolation(
                "money.currency.invalid",
                details={"currency": self.currency},
            )
        object.__setattr__(self, "amount", amount)

    def __add__(self, other: Money) -> Money:
        if self.currency != other.currency:
            raise InvariantViolation(
                "money.currency.mismatch",
                details={"left": self.currency, "right": other.currency},
            )
        return Money(amount=self.amount + other.amount, currency=self.currency)


@dataclass(frozen=True, slots=True)
class Fte:
    """Full-time equivalent in (0, 1.5]; 1.0 is full time."""

    value: Decimal

    def __post_init__(self) -> None:
        value = _decimal(self.value, "fte.value.invalid")
        if value <= 0 or value > Decimal("1.5"):
            raise InvariantViolation("fte.value.out_of_range", details={"value": str(value)})
        object.__setattr__(self, "value", value)
