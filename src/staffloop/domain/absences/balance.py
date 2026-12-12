"""Leave balance aggregate: reservation, release, consumption, adjustment.

The balance is the only place that can answer "does the employee have enough days". A
request reserves days while pending, releases them on rejection/cancellation, and converts
them to used days when the absence is materialized. Validation and reservation are separate:
a pure validity decision never mutates a balance.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
from uuid import UUID

from staffloop.domain.absences.absence_type import AbsenceUnit
from staffloop.domain.shared.entity import AggregateRoot
from staffloop.domain.shared.errors import InvariantViolation


def _days(value: object, *, field: str) -> Decimal:
    try:
        parsed = Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise InvariantViolation("balance.days.invalid", details={"field": field}) from exc
    if not parsed.is_finite():
        raise InvariantViolation("balance.days.invalid", details={"field": field})
    return parsed


@dataclass(eq=False, kw_only=True)
class LeaveBalance(AggregateRoot[UUID]):
    """Entitlement and reservations for one employee, type and year."""

    organization_id: UUID
    employee_id: UUID
    absence_type_id: UUID
    period_year: int
    unit: AbsenceUnit
    entitlement_days: Decimal
    carried_over_days: Decimal = Decimal("0")
    used_days: Decimal = Decimal("0")
    pending_days: Decimal = Decimal("0")
    adjustment_days: Decimal = Decimal("0")
    expires_at: date | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.unit, AbsenceUnit):
            raise InvariantViolation("balance.unit.invalid", details={"unit": str(self.unit)})
        if not 2000 <= self.period_year <= 2100:
            raise InvariantViolation("balance.period_year.invalid")
        for name in ("entitlement_days", "carried_over_days", "used_days", "pending_days"):
            value = _days(getattr(self, name), field=name)
            if value < 0:
                raise InvariantViolation("balance.days.negative", details={"field": name})
            object.__setattr__(self, name, value)
        object.__setattr__(
            self,
            "adjustment_days",
            _days(self.adjustment_days, field="adjustment_days"),
        )
        if self.available_days < 0:
            raise InvariantViolation("balance.overdrawn")

    @classmethod
    def grant(
        cls,
        *,
        balance_id: UUID,
        organization_id: UUID,
        employee_id: UUID,
        absence_type_id: UUID,
        period_year: int,
        unit: AbsenceUnit,
        entitlement_days: object,
        carried_over_days: object = Decimal("0"),
        used_days: object = Decimal("0"),
        pending_days: object = Decimal("0"),
        adjustment_days: object = Decimal("0"),
        expires_at: date | None = None,
    ) -> LeaveBalance:
        """Create a balance from an accrual/grant."""
        return cls(
            id=balance_id,
            organization_id=organization_id,
            employee_id=employee_id,
            absence_type_id=absence_type_id,
            period_year=period_year,
            unit=unit,
            entitlement_days=_days(entitlement_days, field="entitlement_days"),
            carried_over_days=_days(carried_over_days, field="carried_over_days"),
            used_days=_days(used_days, field="used_days"),
            pending_days=_days(pending_days, field="pending_days"),
            adjustment_days=_days(adjustment_days, field="adjustment_days"),
            expires_at=expires_at,
        )

    @property
    def total_days(self) -> Decimal:
        return self.entitlement_days + self.carried_over_days + self.adjustment_days

    @property
    def available_days(self) -> Decimal:
        return self.total_days - self.used_days - self.pending_days

    def reserve(self, days: object) -> None:
        """Reserve days for a pending request."""
        amount = self._positive(days)
        if amount > self.available_days:
            raise InvariantViolation(
                "balance.insufficient",
                details={"requested": str(amount), "available": str(self.available_days)},
            )
        self.pending_days += amount
        self.version += 1

    def release(self, days: object) -> None:
        """Release reserved days after a rejection, cancellation or veto."""
        amount = self._positive(days)
        if amount > self.pending_days:
            raise InvariantViolation(
                "balance.release.exceeds_pending",
                details={"requested": str(amount), "pending": str(self.pending_days)},
            )
        self.pending_days -= amount
        self.version += 1

    def consume(self, days: object) -> None:
        """Convert reserved days into used days when an absence materializes."""
        amount = self._positive(days)
        if amount > self.pending_days:
            raise InvariantViolation(
                "balance.consume.exceeds_pending",
                details={"requested": str(amount), "pending": str(self.pending_days)},
            )
        self.pending_days -= amount
        self.used_days += amount
        self.version += 1

    def restore_consumed(self, days: object) -> None:
        """Reverse a consumption after a veto or cancellation of a materialized absence."""
        amount = self._positive(days)
        if amount > self.used_days:
            raise InvariantViolation(
                "balance.restore_consumed.exceeds_used",
                details={"requested": str(amount), "used": str(self.used_days)},
            )
        self.used_days -= amount
        self.version += 1

    def adjust(self, days: object) -> None:
        """Apply a signed adjustment without breaking the non-negative invariant."""
        amount = _days(days, field="adjustment_days")
        if self.available_days + amount < 0:
            raise InvariantViolation("balance.adjustment.overdraws")
        self.adjustment_days += amount
        self.version += 1

    def _positive(self, days: object) -> Decimal:
        amount = _days(days, field="days")
        if amount <= 0:
            raise InvariantViolation("balance.days.not_positive")
        return amount

    @classmethod
    def reconstitute(cls, **values: object) -> LeaveBalance:
        """Rebuild from persistence without emitting events."""
        return cls(**values)  # type: ignore[arg-type]
