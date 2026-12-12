"""Small immutable value objects shared by the domain.

Only value objects with a real user are added here (YAGNI). Money and FTE are used by the
people/contracts aggregate; DateRange and Days arrive with the absence engine.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date, datetime, timedelta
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


@dataclass(frozen=True, slots=True)
class DateRange:
    """Inclusive date range ``[starts_on, ends_on]``.

    Availability and absence intervals are inclusive on both ends (SPEC/14 AV-4). The range
    is a value object so that an inverted range fails at construction instead of leaking an
    invalid interval into coverage or conflict calculations.
    """

    starts_on: date
    ends_on: date

    def __post_init__(self) -> None:
        if (
            not isinstance(self.starts_on, date)
            or not isinstance(self.ends_on, date)
            or isinstance(self.starts_on, datetime)
            or isinstance(self.ends_on, datetime)
        ):
            raise InvariantViolation("date_range.invalid")
        if self.ends_on < self.starts_on:
            raise InvariantViolation(
                "date_range.invalid",
                details={
                    "starts_on": self.starts_on.isoformat(),
                    "ends_on": self.ends_on.isoformat(),
                },
            )

    @property
    def days(self) -> int:
        """Number of calendar dates in the inclusive range."""
        return (self.ends_on - self.starts_on).days + 1

    def __iter__(self) -> Iterator[date]:
        current = self.starts_on
        while True:
            yield current
            if current >= self.ends_on:
                break
            current += timedelta(days=1)

    def contains(self, day: date) -> bool:
        return self.starts_on <= day <= self.ends_on

    def overlaps(self, other: DateRange) -> bool:
        """True when the ranges share at least one date; adjacent ranges do not overlap."""
        return self.starts_on <= other.ends_on and other.starts_on <= self.ends_on
