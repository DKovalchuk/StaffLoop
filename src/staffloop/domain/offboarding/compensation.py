"""Unused-leave compensation in days (SPEC/15 §17, AC-05).

StaffLoop computes days, not money: payroll calculation is a non-goal. Every annual leave
bucket contributes ``max(0, entitlement + carry-over + adjustment - used - pending)``; a
negative bucket contributes zero and never offsets another year (no clawback in Tier-0).
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from uuid import UUID

from staffloop.domain.shared.errors import InvariantViolation

ZERO = Decimal("0")


def _decimal(value: object, *, code: str) -> Decimal:
    try:
        parsed = value if isinstance(value, Decimal) else Decimal(str(value))
    except (ArithmeticError, TypeError, ValueError) as error:
        raise InvariantViolation(code) from error
    if not parsed.is_finite():
        raise InvariantViolation(code)
    return parsed


@dataclass(frozen=True, slots=True)
class LeaveBucket:
    """One annual leave year: the fields the compensation calculator reads."""

    period_year: int
    entitlement_days: Decimal = ZERO
    carried_over_days: Decimal = ZERO
    used_days: Decimal = ZERO
    pending_days: Decimal = ZERO
    adjustment_days: Decimal = ZERO

    def __post_init__(self) -> None:
        if not isinstance(self.period_year, int) or not 2000 <= self.period_year <= 2100:
            raise InvariantViolation(
                "compensation.period_year.invalid",
                details={"period_year": str(self.period_year)},
            )
        for field in (
            "entitlement_days",
            "carried_over_days",
            "used_days",
            "pending_days",
            "adjustment_days",
        ):
            object.__setattr__(
                self,
                field,
                _decimal(getattr(self, field), code=f"compensation.{field}.invalid"),
            )
        if self.entitlement_days < ZERO:
            raise InvariantViolation("compensation.entitlement.invalid")
        for field in ("carried_over_days", "used_days", "pending_days"):
            if getattr(self, field) < ZERO:
                raise InvariantViolation(f"compensation.{field}.invalid")

    @property
    def total_days(self) -> Decimal:
        return self.entitlement_days + self.carried_over_days + self.adjustment_days

    @property
    def available_days(self) -> Decimal:
        available = self.total_days - self.used_days - self.pending_days
        return available if available > ZERO else ZERO


def unused_leave_days(buckets: Iterable[LeaveBucket]) -> Decimal:
    """Return the total compensable annual leave days for all buckets."""
    total = ZERO
    for bucket in buckets:
        if not isinstance(bucket, LeaveBucket):
            raise InvariantViolation("compensation.bucket.invalid")
        total += bucket.available_days
    return total


__all__ = ["CompensationRule", "LeaveBucket", "unused_leave_days"]


@dataclass(frozen=True, slots=True)
class CompensationRule:
    """One effective-dated ``compensation_rules`` row (art. 119 unused leave)."""

    code: str
    method: str
    rate_basis: str
    multiplier: Decimal
    effective_from: date
    legal_basis: str | None = None
    absence_type_id: UUID | None = None
    includes_allowances: bool = False
    effective_to: date | None = None
    is_active: bool = True

    def __post_init__(self) -> None:
        if not self.code.strip():
            raise InvariantViolation("compensation.rule.code.empty")
        if self.method not in {"unused_leave", "severance", "notice_pay"}:
            raise InvariantViolation("compensation.rule.method.invalid")
        if self.rate_basis not in {"average_daily", "monthly_base", "none"}:
            raise InvariantViolation("compensation.rule.rate_basis.invalid")
        object.__setattr__(
            self,
            "multiplier",
            _decimal(self.multiplier, code="compensation.rule.multiplier.invalid"),
        )
        if self.multiplier < ZERO:
            raise InvariantViolation("compensation.rule.multiplier.invalid")
        if self.effective_to is not None and self.effective_to <= self.effective_from:
            raise InvariantViolation("compensation.rule.effective_range.invalid")

    def covers(self, on_date: date) -> bool:
        return (
            self.is_active
            and self.effective_from <= on_date
            and (self.effective_to is None or on_date < self.effective_to)
        )
