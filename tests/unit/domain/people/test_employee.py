"""Employee aggregate: hire, lifecycle transitions, contract consistency."""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal
from uuid import uuid4

import pytest

from staffloop.domain.people.contract import ContractTerm, EmploymentContract
from staffloop.domain.people.employee import Employee, EmployeeStatus, TerminationReason
from staffloop.domain.shared.errors import InvalidTransition, InvariantViolation
from staffloop.domain.shared.value_objects import Fte, Money

pytestmark = pytest.mark.unit

ORG = uuid4()
PERSON = uuid4()
UNIT = uuid4()
SCHEDULE = uuid4()
NOW = datetime(2026, 1, 10, 9, 0, tzinfo=UTC)


def contract(**overrides: object) -> EmploymentContract:
    values: dict[str, object] = {
        "id": uuid4(),
        "organization_id": ORG,
        "employee_id": None,  # filled by make_employee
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
    item = EmploymentContract(**values)  # type: ignore[arg-type]
    return item


def make_employee(**overrides: object) -> Employee:
    employee_id = overrides.pop("employee_id", uuid4())
    item = contract(employee_id=employee_id)
    values: dict[str, object] = {
        "employee_id": employee_id,
        "organization_id": ORG,
        "person_id": PERSON,
        "employee_no": "E-001",
        "org_unit_id": UNIT,
        "schedule_id": SCHEDULE,
        "hire_date": date(2026, 1, 10),
        "fte": Fte(Decimal("1")),
        "contract": item,
        "now": NOW,
    }
    values.update(overrides)
    return Employee.hire(**values)  # type: ignore[arg-type]


def test_hire_sets_active_status_and_records_event() -> None:
    employee = make_employee()

    assert employee.status is EmployeeStatus.ACTIVE
    assert employee.version == 1
    assert employee.current_contract is not None
    events = employee.pull_events()
    assert [event.event_type for event in events] == ["employee.hired"]
    assert events[0].aggregate_id == employee.id


def test_manager_cannot_be_self() -> None:
    employee_id = uuid4()
    with pytest.raises(InvariantViolation):
        make_employee(employee_id=employee_id, manager_employee_id=employee_id)


def test_contract_must_belong_to_the_employee() -> None:
    with pytest.raises(InvariantViolation):
        make_employee(contract=contract(employee_id=uuid4()))


def test_contract_fte_must_match_employee_fte() -> None:
    with pytest.raises(InvariantViolation):
        make_employee(contract=contract(fte=Fte(Decimal("0.5"))))


def test_leave_transitions() -> None:
    employee = make_employee()
    employee.pull_events()

    employee.start_leave(now=NOW)
    assert employee.status is EmployeeStatus.ON_LEAVE
    assert employee.version == 2
    assert [event.event_type for event in employee.pull_events()] == ["employee.leave_started"]

    employee.return_from_leave(now=NOW)
    assert employee.status is EmployeeStatus.ACTIVE
    assert employee.version == 3


def test_return_from_leave_requires_on_leave() -> None:
    employee = make_employee()
    with pytest.raises(InvalidTransition):
        employee.return_from_leave(now=NOW)


def test_offboarding_requires_active_or_on_leave() -> None:
    employee = make_employee()
    employee.begin_offboarding(now=NOW)
    assert employee.status is EmployeeStatus.LEAVING

    with pytest.raises(InvalidTransition):
        employee.begin_offboarding(now=NOW)


def test_termination_requires_leaving_status() -> None:
    employee = make_employee()
    with pytest.raises(InvalidTransition):
        employee.terminate(now=NOW, on=date(2026, 2, 1), reason=TerminationReason.RESIGNATION)


def test_termination_and_alumni() -> None:
    employee = make_employee()
    employee.begin_offboarding(now=NOW)
    employee.terminate(
        now=NOW,
        on=date(2026, 2, 1),
        reason=TerminationReason.RESIGNATION,
    )

    assert employee.status is EmployeeStatus.TERMINATED
    assert employee.termination_date == date(2026, 2, 1)
    assert employee.termination_reason is TerminationReason.RESIGNATION
    assert employee.current_contract is None
    assert not employee.contracts[0].is_current

    employee.archive_as_alumni(now=NOW)
    assert employee.status is EmployeeStatus.ALUMNI


def test_alumni_requires_terminated_status() -> None:
    employee = make_employee()
    with pytest.raises(InvalidTransition):
        employee.archive_as_alumni(now=NOW)


def test_adding_a_current_contract_replaces_the_current_flag() -> None:
    employee = make_employee()
    first = employee.current_contract
    assert first is not None
    employee.pull_events()

    second = contract(
        employee_id=employee.id,
        contract_no="CIM-002",
        start_date=date(2027, 1, 10),
        effective_from=date(2027, 1, 10),
        is_current=True,
    )
    employee.add_contract(second, now=NOW)

    assert employee.current_contract is not None
    assert employee.current_contract.id == second.id
    assert employee.contracts[0].is_current is False
    assert [event.event_type for event in employee.pull_events()] == ["employee.contract_added"]


def test_reconstitute_rejects_inconsistent_stored_state() -> None:
    employee = make_employee()
    base = {
        "id": employee.id,
        "organization_id": ORG,
        "person_id": PERSON,
        "employee_no": "E-001",
        "org_unit_id": UNIT,
        "schedule_id": SCHEDULE,
        "hire_date": date(2026, 1, 10),
        "fte": Fte(Decimal("1")),
        "status": EmployeeStatus.ACTIVE,
        "contracts": employee.contracts,
    }
    with pytest.raises(InvariantViolation):
        Employee.reconstitute(**{**base, "manager_employee_id": employee.id})
    with pytest.raises(InvariantViolation):
        Employee.reconstitute(**{**base, "termination_date": date(2026, 1, 1)})
    with pytest.raises(InvariantViolation):
        Employee.reconstitute(**{**base, "status": EmployeeStatus.TERMINATED})
    with pytest.raises(InvariantViolation):
        Employee.reconstitute(**{**base, "probation_end_date": date(2025, 1, 1)})


def test_multiple_current_contracts_are_rejected() -> None:
    employee = make_employee()
    second = contract(employee_id=employee.id, contract_no="CIM-002")
    with pytest.raises(InvariantViolation):
        Employee.reconstitute(
            id=employee.id,
            organization_id=ORG,
            person_id=PERSON,
            employee_no="E-001",
            org_unit_id=UNIT,
            schedule_id=SCHEDULE,
            hire_date=date(2026, 1, 10),
            fte=Fte(Decimal("1")),
            status=EmployeeStatus.ACTIVE,
            contracts=(*employee.contracts, second),
        )


def test_contract_must_be_current_to_start_employment() -> None:
    employee_id = uuid4()
    with pytest.raises(InvariantViolation):
        make_employee(
            employee_id=employee_id,
            contract=contract(employee_id=employee_id, is_current=False),
        )


def test_terminate_rejects_a_date_before_hire() -> None:
    employee = make_employee()
    employee.begin_offboarding(now=NOW)
    with pytest.raises(InvariantViolation):
        employee.terminate(
            now=NOW,
            on=date(2025, 1, 1),
            reason=TerminationReason.RESIGNATION,
        )


def test_add_contract_rejects_another_employee() -> None:
    employee = make_employee()
    with pytest.raises(InvariantViolation):
        employee.add_contract(
            contract(employee_id=uuid4(), contract_no="CIM-002"),
            now=NOW,
        )


def test_add_contract_rejects_fte_mismatch() -> None:
    employee = make_employee()
    with pytest.raises(InvariantViolation):
        employee.add_contract(
            contract(
                employee_id=employee.id,
                contract_no="CIM-002",
                fte=Fte(Decimal("0.5")),
            ),
            now=NOW,
        )


def test_cancel_offboarding_returns_a_leaving_employee_to_active() -> None:
    employee = make_employee()
    employee.begin_offboarding(now=NOW)

    employee.cancel_offboarding(now=NOW)

    assert employee.status is EmployeeStatus.ACTIVE
    assert [event.event_type for event in employee.pull_events()][
        -1
    ] == "employee.leaving_cancelled"


def test_cancel_offboarding_requires_the_leaving_state() -> None:
    employee = make_employee()

    with pytest.raises(InvalidTransition):
        employee.cancel_offboarding(now=NOW)
