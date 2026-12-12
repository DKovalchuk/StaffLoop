"""LeaveBalance reservation, release, consumption and adjustments."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from uuid import uuid4

import pytest

from staffloop.domain.absences.absence_type import AbsenceUnit
from staffloop.domain.absences.balance import LeaveBalance
from staffloop.domain.shared.errors import InvariantViolation

pytestmark = pytest.mark.unit

ORG = uuid4()
EMPLOYEE = uuid4()
TYPE = uuid4()


def make_balance(**overrides: object) -> LeaveBalance:
    values: dict[str, object] = {
        "balance_id": uuid4(),
        "organization_id": ORG,
        "employee_id": EMPLOYEE,
        "absence_type_id": TYPE,
        "period_year": 2026,
        "unit": AbsenceUnit.CALENDAR_DAYS,
        "entitlement_days": Decimal("28"),
    }
    values.update(overrides)
    return LeaveBalance.grant(**values)  # type: ignore[arg-type]


def test_grant_sets_available_and_starts_at_version_zero() -> None:
    balance = make_balance()
    assert balance.available_days == Decimal("28")
    assert balance.version == 0
    assert balance.expires_at is None


def test_reserve_at_the_boundary_then_reject_more() -> None:
    balance = make_balance()
    balance.reserve(Decimal("28"))
    assert balance.pending_days == Decimal("28")
    assert balance.available_days == Decimal("0")
    assert balance.version == 1

    with pytest.raises(InvariantViolation):
        balance.reserve(Decimal("0.01"))
    assert balance.pending_days == Decimal("28")


def test_release_returns_pending_days() -> None:
    balance = make_balance()
    balance.reserve(Decimal("10"))
    balance.release(Decimal("4"))
    assert balance.pending_days == Decimal("6")
    assert balance.version == 2

    with pytest.raises(InvariantViolation):
        balance.release(Decimal("7"))


def test_consume_moves_pending_to_used() -> None:
    balance = make_balance()
    balance.reserve(Decimal("10"))
    balance.consume(Decimal("10"))
    assert balance.pending_days == Decimal("0")
    assert balance.used_days == Decimal("10")
    assert balance.available_days == Decimal("18")
    assert balance.version == 2

    with pytest.raises(InvariantViolation):
        balance.consume(Decimal("1"))


def test_adjustment_can_increase_or_decrease_entitlement() -> None:
    balance = make_balance()
    balance.adjust(Decimal("2"))
    balance.adjust(Decimal("-4"))
    assert balance.adjustment_days == Decimal("-2")
    assert balance.available_days == Decimal("26")

    with pytest.raises(InvariantViolation):
        balance.adjust(Decimal("-27"))


def test_overlapping_reservations_cannot_exceed_entitlement() -> None:
    balance = make_balance(used_days=Decimal("10"))
    balance.reserve(Decimal("10"))
    with pytest.raises(InvariantViolation):
        balance.reserve(Decimal("9"))


def test_days_must_be_positive_finite_decimals() -> None:
    balance = make_balance()
    for invalid in (Decimal("0"), Decimal("-1"), Decimal("NaN")):
        with pytest.raises(InvariantViolation):
            balance.reserve(invalid)


def test_period_and_unit_are_validated() -> None:
    with pytest.raises(InvariantViolation):
        make_balance(period_year=1999)
    with pytest.raises(InvariantViolation):
        make_balance(unit="days")


def test_expiry_is_a_date() -> None:
    balance = make_balance(expires_at=date(2027, 3, 31))
    assert balance.expires_at == date(2027, 3, 31)


def test_invalid_decimal_and_negative_fields_are_typed_errors() -> None:
    with pytest.raises(InvariantViolation):
        make_balance(entitlement_days="not-a-number")
    with pytest.raises(InvariantViolation):
        make_balance(used_days=Decimal("-1"))
    with pytest.raises(InvariantViolation):
        make_balance(used_days=Decimal("29"))


def test_reconstitute_preserves_balance() -> None:
    balance = make_balance(used_days=Decimal("2"), pending_days=Decimal("3"))
    restored = LeaveBalance.reconstitute(
        id=balance.id,
        version=balance.version,
        organization_id=balance.organization_id,
        employee_id=balance.employee_id,
        absence_type_id=balance.absence_type_id,
        period_year=balance.period_year,
        unit=balance.unit,
        entitlement_days=balance.entitlement_days,
        used_days=balance.used_days,
        pending_days=balance.pending_days,
    )
    assert restored.available_days == Decimal("23")


def test_insufficient_reservation_has_a_typed_code() -> None:
    balance = make_balance()
    with pytest.raises(InvariantViolation) as error:
        balance.reserve(Decimal("29"))
    assert error.value.code == "balance.insufficient"
