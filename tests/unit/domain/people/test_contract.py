"""EmploymentContract invariants."""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal
from uuid import uuid4

import pytest

from staffloop.domain.people.contract import ContractTerm, EmploymentContract
from staffloop.domain.shared.errors import InvariantViolation
from staffloop.domain.shared.value_objects import Fte, Money

pytestmark = pytest.mark.unit

ORG = uuid4()
EMPLOYEE = uuid4()


def contract(**overrides: object) -> EmploymentContract:
    values: dict[str, object] = {
        "id": uuid4(),
        "organization_id": ORG,
        "employee_id": EMPLOYEE,
        "contract_no": "CIM-001",
        "contract_type": "cim",
        "term_type": ContractTerm.INDEFINITE,
        "start_date": date(2026, 1, 10),
        "end_date": None,
        "probation_applies": False,
        "probation_months": None,
        "probation_end_date": None,
        "weekly_hours": Decimal("40"),
        "fte": Fte(Decimal("1")),
        "gross_salary": Money(amount=Decimal("15000"), currency="MDL"),
        "signed_at": datetime(2026, 1, 5, tzinfo=UTC),
        "effective_from": date(2026, 1, 10),
        "effective_to": None,
        "terminated_at": None,
        "termination_reason": None,
        "is_current": True,
        "version": 0,
    }
    values.update(overrides)
    return EmploymentContract(**values)  # type: ignore[arg-type]


def test_valid_indefinite_contract() -> None:
    item = contract()
    assert item.is_current
    assert item.term_type is ContractTerm.INDEFINITE
    assert item.gross_salary.currency == "MDL"


def test_fixed_term_requires_end_date() -> None:
    with pytest.raises(InvariantViolation):
        contract(term_type=ContractTerm.FIXED_TERM, end_date=None)


def test_fixed_term_accepts_end_date_after_start() -> None:
    item = contract(term_type=ContractTerm.FIXED_TERM, end_date=date(2026, 7, 10))
    assert item.end_date == date(2026, 7, 10)


def test_end_date_must_be_after_start() -> None:
    with pytest.raises(InvariantViolation):
        contract(term_type=ContractTerm.FIXED_TERM, end_date=date(2026, 1, 10))


def test_probation_is_capped_at_six_months() -> None:
    with pytest.raises(InvariantViolation):
        contract(
            probation_applies=True,
            probation_months=Decimal("6"),
            probation_end_date=date(2026, 8, 1),
        )


def test_probation_end_must_follow_start() -> None:
    with pytest.raises(InvariantViolation):
        contract(
            probation_applies=True,
            probation_months=Decimal("2"),
            probation_end_date=date(2026, 1, 1),
        )


def test_termination_marks_contract_not_current() -> None:
    terminated = contract().terminate(on=date(2026, 6, 30), reason="resignation")

    assert terminated.terminated_at == date(2026, 6, 30)
    assert not terminated.is_current
    assert terminated.termination_reason == "resignation"


def test_unsupported_contract_type_is_rejected() -> None:
    with pytest.raises(InvariantViolation):
        contract(contract_type="service")


def test_indefinite_contract_rejects_end_date() -> None:
    with pytest.raises(InvariantViolation):
        contract(end_date=date(2026, 7, 1))


def test_effective_period_must_be_ordered() -> None:
    with pytest.raises(InvariantViolation):
        contract(effective_to=date(2026, 1, 10))


def test_weekly_hours_must_be_non_negative() -> None:
    with pytest.raises(InvariantViolation):
        contract(weekly_hours=Decimal("-1"))


def test_probation_months_are_required() -> None:
    with pytest.raises(InvariantViolation):
        contract(probation_applies=True, probation_months=None, probation_end_date=date(2026, 3, 1))


def test_probation_end_date_is_required() -> None:
    with pytest.raises(InvariantViolation):
        contract(probation_applies=True, probation_months=Decimal("2"))


def test_signed_at_must_be_aware() -> None:
    with pytest.raises(InvariantViolation):
        contract(signed_at=datetime(2026, 1, 5))


def test_termination_fields_must_be_consistent() -> None:
    with pytest.raises(InvariantViolation):
        contract(terminated_at=date(2025, 1, 1), termination_reason="resignation")
    with pytest.raises(InvariantViolation):
        contract(terminated_at=date(2026, 2, 1), termination_reason=None)


def test_terminate_rejects_a_date_before_start() -> None:
    with pytest.raises(InvariantViolation):
        contract().terminate(on=date(2026, 1, 1), reason="resignation")


def test_marking_a_non_current_contract_is_a_no_op() -> None:
    item = contract(is_current=False)
    assert item.mark_not_current() is item
