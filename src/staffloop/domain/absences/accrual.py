"""Annual accrual calculator (SPEC/15_POLICY_ENGINE.md §14).

Cumulative formula: the entitlement rate times completed full months divided by twelve,
rounded half-up at two places. Monthly rounded amounts are never summed (12 x 2.33 would
contradict the 28-day entitlement). The first-year gate makes the balance unavailable before
the configured number of completed months.
"""

from __future__ import annotations

from calendar import monthrange
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from staffloop.domain.absences.absence_type import AbsenceUnit
from staffloop.domain.shared.errors import InvariantViolation
from staffloop.domain.shared.value_objects import Fte

_MONTHS_IN_YEAR = Decimal("12")
_DAYS_QUANTUM = Decimal("0.01")


def _decimal(value: object, code: str) -> Decimal:
    try:
        parsed = value if isinstance(value, Decimal) else Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise InvariantViolation(code) from exc
    if not parsed.is_finite():
        raise InvariantViolation(code)
    return parsed


@dataclass(frozen=True, slots=True, kw_only=True)
class AnnualAccrualRule:
    """Effective-dated accrual parameters; the policy layer selects the version."""

    entitlement_days: Decimal
    unit: AbsenceUnit = AbsenceUnit.CALENDAR_DAYS
    prorate_by_fte: bool = False
    first_year_months: int = 6

    def __post_init__(self) -> None:
        if not isinstance(self.unit, AbsenceUnit):
            raise InvariantViolation("accrual.unit.invalid")
        entitlement = _decimal(self.entitlement_days, "accrual.entitlement.invalid")
        if entitlement <= 0:
            raise InvariantViolation("accrual.entitlement.invalid")
        if not isinstance(self.first_year_months, int) or self.first_year_months < 0:
            raise InvariantViolation("accrual.first_year_months.invalid")
        object.__setattr__(self, "entitlement_days", entitlement)


@dataclass(frozen=True, slots=True)
class AnnualAccrual:
    """Accrual result for one employee at one ``as_of`` date."""

    completed_months: int
    accrued_total: Decimal
    available: Decimal
    first_year_eligible: bool
    entitlement_days: Decimal
    unit: AbsenceUnit


def _completed_months(hire_date: date, as_of: date) -> int:
    months = (as_of.year - hire_date.year) * 12 + (as_of.month - hire_date.month)
    target_month_end = monthrange(as_of.year, as_of.month)[1]
    if as_of.day < min(hire_date.day, target_month_end):
        months -= 1
    return months


def calculate_annual_accrual(
    *,
    hire_date: date,
    as_of: date,
    rule: AnnualAccrualRule,
    used_days: object = Decimal("0"),
    pending_days: object = Decimal("0"),
    fte: object = Decimal("1"),
) -> AnnualAccrual:
    """Compute the accrued total, the gated available amount and the eligibility gate."""
    if not isinstance(hire_date, date) or not isinstance(as_of, date):
        raise InvariantViolation("accrual.date.invalid")
    if as_of < hire_date:
        raise InvariantViolation(
            "accrual.as_of_before_hire",
            details={"hire_date": hire_date.isoformat(), "as_of": as_of.isoformat()},
        )
    used = _decimal(used_days, "accrual.used_days.invalid")
    pending = _decimal(pending_days, "accrual.pending_days.invalid")
    if used < 0:
        raise InvariantViolation("accrual.used_days.invalid")
    if pending < 0:
        raise InvariantViolation("accrual.pending_days.invalid")

    factor = (
        Fte(_decimal(fte, "accrual.fte.invalid")).value if rule.prorate_by_fte else Decimal("1")
    )
    rate = rule.entitlement_days * factor
    completed_months = _completed_months(hire_date, as_of)

    accrued_total = (rate * completed_months / _MONTHS_IN_YEAR).quantize(
        _DAYS_QUANTUM, rounding=ROUND_HALF_UP
    )
    eligible = completed_months >= rule.first_year_months
    available = (
        max(Decimal("0"), accrued_total - used - pending).quantize(
            _DAYS_QUANTUM, rounding=ROUND_HALF_UP
        )
        if eligible
        else Decimal("0.00")
    )

    return AnnualAccrual(
        completed_months=completed_months,
        accrued_total=accrued_total,
        available=available,
        first_year_eligible=eligible,
        entitlement_days=rule.entitlement_days,
        unit=rule.unit,
    )
