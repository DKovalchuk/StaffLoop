"""Employee aggregate persistence: mapper round-trip and optimistic locking."""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from staffloop.domain.people.contract import ContractTerm, EmploymentContract
from staffloop.domain.people.employee import Employee, EmployeeStatus, TerminationReason
from staffloop.domain.shared.errors import ConcurrencyConflict
from staffloop.domain.shared.value_objects import Fte, Money
from staffloop.infrastructure.db.repositories.employee import SqlEmployeeRepository
from tests.integration.support import MigratedDb

pytestmark = pytest.mark.integration

NOW = datetime(2026, 1, 10, 9, 0, tzinfo=UTC)
ORG = UUID("10000000-0000-4000-8000-000000000100")
PERSON = UUID("10000000-0000-4000-8000-000000000101")
UNIT = UUID("10000000-0000-4000-8000-000000000102")
SCHEDULE = UUID("10000000-0000-4000-8000-000000000103")


def seed_people(engine: object) -> None:
    with engine.begin() as connection:  # type: ignore[attr-defined]
        connection.execute(
            text(
                "INSERT INTO organizations (id, code, name, legal_name, country_code) "
                "VALUES (:id, 'ORG-EMP', 'StaffLoop', 'StaffLoop SRL', 'MD')"
            ),
            {"id": ORG},
        )
        connection.execute(
            text(
                "INSERT INTO people (id, organization_id, first_name, last_name, locale) "
                "VALUES (:id, :org, 'Test', 'Employee', 'ru')"
            ),
            {"id": PERSON, "org": ORG},
        )
        connection.execute(
            text(
                "INSERT INTO org_units "
                "(id, organization_id, code, name, unit_type, path) "
                "VALUES (:id, :org, 'UNIT', 'Unit', 'department', :path)"
            ),
            {"id": UNIT, "org": ORG, "path": f"/{UNIT}/"},
        )
        connection.execute(
            text(
                "INSERT INTO work_schedules "
                "(id, organization_id, code, name, kind, weekly_hours, effective_from) "
                "VALUES (:id, :org, 'W40', '40 hours', 'weekly', 40, :from_date)"
            ),
            {"id": SCHEDULE, "org": ORG, "from_date": date(2026, 1, 1)},
        )


def make_contract(*, employee_id: UUID, current: bool = True) -> EmploymentContract:
    return EmploymentContract(
        id=uuid4(),
        organization_id=ORG,
        employee_id=employee_id,
        contract_no=f"CIM-{employee_id.hex[:6]}",
        contract_type="cim",
        term_type=ContractTerm.INDEFINITE,
        start_date=date(2026, 1, 10),
        end_date=None,
        probation_applies=False,
        probation_months=None,
        probation_end_date=None,
        weekly_hours=Decimal("40"),
        fte=Fte(Decimal("1")),
        gross_salary=Money(Decimal("15000"), "MDL"),
        signed_at=datetime(2026, 1, 5, tzinfo=UTC),
        effective_from=date(2026, 1, 10),
        effective_to=None,
        terminated_at=None,
        termination_reason=None,
        is_current=current,
        version=0,
    )


def make_employee() -> Employee:
    employee_id = uuid4()
    return Employee.hire(
        employee_id=employee_id,
        organization_id=ORG,
        person_id=PERSON,
        employee_no=f"E-{employee_id.hex[:4]}",
        org_unit_id=UNIT,
        schedule_id=SCHEDULE,
        hire_date=date(2026, 1, 10),
        fte=Fte(Decimal("1")),
        contract=make_contract(employee_id=employee_id),
        now=NOW,
    )


def test_employee_round_trip_and_optimistic_lock(migrated_db: MigratedDb) -> None:
    seed_people(migrated_db.engine)
    employee = make_employee()

    with Session(migrated_db.engine) as session, session.begin():
        SqlEmployeeRepository(session).add(employee)

    with Session(migrated_db.engine) as session:
        loaded = SqlEmployeeRepository(session).get(employee.id)

    assert loaded is not None
    assert loaded.status is EmployeeStatus.ACTIVE
    assert loaded.version == 1
    assert loaded.current_contract is not None
    assert loaded.current_contract.gross_salary.amount == Decimal("15000.00")

    loaded.start_leave(now=NOW)
    assert loaded.version == 2
    with Session(migrated_db.engine) as session, session.begin():
        SqlEmployeeRepository(session).save(loaded, expected_version=1)

    with Session(migrated_db.engine) as session:
        reloaded = SqlEmployeeRepository(session).get(employee.id)
        assert reloaded is not None
        assert reloaded.status is EmployeeStatus.ON_LEAVE
        assert reloaded.version == 2
        with pytest.raises(ConcurrencyConflict):
            SqlEmployeeRepository(session).save(reloaded, expected_version=1)


def test_termination_is_persisted_with_the_contract(migrated_db: MigratedDb) -> None:
    seed_people(migrated_db.engine)
    employee = make_employee()

    with Session(migrated_db.engine) as session, session.begin():
        SqlEmployeeRepository(session).add(employee)

    with Session(migrated_db.engine) as session:
        loaded = SqlEmployeeRepository(session).get(employee.id)
    assert loaded is not None
    loaded.begin_offboarding(now=NOW)
    loaded.terminate(now=NOW, on=date(2026, 3, 1), reason=TerminationReason.RESIGNATION)
    with Session(migrated_db.engine) as session, session.begin():
        SqlEmployeeRepository(session).save(loaded, expected_version=1)

    with Session(migrated_db.engine) as session:
        reloaded = SqlEmployeeRepository(session).get(employee.id)
        contract = session.execute(
            text(
                "SELECT is_current, terminated_at FROM employment_contracts WHERE employee_id = :id"
            ),
            {"id": employee.id},
        ).one()
    assert reloaded is not None
    assert reloaded.status is EmployeeStatus.TERMINATED
    assert reloaded.current_contract is None
    assert not contract.is_current
    assert contract.terminated_at == date(2026, 3, 1)
