"""SQLAlchemy repository for the Employee aggregate."""

from __future__ import annotations

from typing import Any, cast
from uuid import UUID

from sqlalchemy import insert, select, update
from sqlalchemy.engine import CursorResult
from sqlalchemy.orm import Session

from staffloop.domain.people.employee import Employee
from staffloop.domain.shared.errors import ConcurrencyConflict
from staffloop.infrastructure.db.mappers.employee import (
    contract_to_row,
    employee_to_row,
    to_domain,
)
from staffloop.infrastructure.db.tables.people import employees, employment_contracts


class SqlEmployeeRepository:
    """Load and save the Employee aggregate with optimistic locking."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def get(self, employee_id: UUID) -> Employee | None:
        row = self._session.execute(
            select(employees).where(employees.c.id == employee_id)
        ).one_or_none()
        if row is None:
            return None
        contract_rows = self._session.execute(
            select(employment_contracts)
            .where(employment_contracts.c.employee_id == employee_id)
            .order_by(employment_contracts.c.start_date)
        ).all()
        return to_domain(row, list(contract_rows))

    def add(self, employee: Employee) -> None:
        row = employee_to_row(employee)
        row["current_contract_id"] = None
        self._session.execute(insert(employees).values(**row))
        for contract in employee.contracts:
            self._session.execute(insert(employment_contracts).values(**contract_to_row(contract)))
        current = employee.current_contract
        if current is not None:
            self._session.execute(
                update(employees)
                .where(employees.c.id == employee.id)
                .values(current_contract_id=current.id)
            )
        self._session.flush()

    def save(self, employee: Employee, *, expected_version: int) -> None:
        row = employee_to_row(employee)
        result = cast(
            "CursorResult[Any]",
            self._session.execute(
                update(employees)
                .where(
                    employees.c.id == employee.id,
                    employees.c.version == expected_version,
                )
                .values(**row)
            ),
        )
        if result.rowcount == 0:
            raise ConcurrencyConflict(
                "employee.version.stale",
                details={"employee_id": str(employee.id), "expected": expected_version},
            )
        for contract in employee.contracts:
            exists = self._session.execute(
                select(employment_contracts.c.id).where(employment_contracts.c.id == contract.id)
            ).scalar_one_or_none()
            values = contract_to_row(contract)
            if exists is None:
                self._session.execute(insert(employment_contracts).values(**values))
            else:
                self._session.execute(
                    update(employment_contracts)
                    .where(employment_contracts.c.id == contract.id)
                    .values(**values)
                )
        self._session.flush()
