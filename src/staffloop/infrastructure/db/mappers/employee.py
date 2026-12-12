"""Explicit mapper between the Employee aggregate and its rows."""

from __future__ import annotations

from typing import Any

from staffloop.domain.people.contract import ContractTerm, EmploymentContract
from staffloop.domain.people.employee import Employee, EmployeeStatus, TerminationReason
from staffloop.domain.shared.value_objects import Fte, Money


def contract_to_domain(row: Any) -> EmploymentContract:
    return EmploymentContract(
        id=row.id,
        organization_id=row.organization_id,
        employee_id=row.employee_id,
        contract_no=row.contract_no,
        contract_type=row.contract_type,
        term_type=ContractTerm(row.term_type),
        start_date=row.start_date,
        end_date=row.end_date,
        probation_applies=row.probation_applies,
        probation_months=row.probation_months,
        probation_end_date=row.probation_end_date,
        weekly_hours=row.weekly_hours,
        fte=Fte(row.fte),
        gross_salary=Money(amount=row.gross_salary, currency=row.currency),
        signed_at=row.signed_at,
        effective_from=row.effective_from,
        effective_to=row.effective_to,
        terminated_at=row.terminated_at,
        termination_reason=row.termination_reason,
        is_current=row.is_current,
        version=row.version,
    )


def to_domain(employee_row: Any, contract_rows: list[Any]) -> Employee:
    return Employee.reconstitute(
        id=employee_row.id,
        version=employee_row.version,
        organization_id=employee_row.organization_id,
        person_id=employee_row.person_id,
        employee_no=employee_row.employee_no,
        org_unit_id=employee_row.org_unit_id,
        schedule_id=employee_row.schedule_id,
        hire_date=employee_row.hire_date,
        fte=Fte(employee_row.fte),
        status=EmployeeStatus(employee_row.status),
        probation_start_date=employee_row.probation_start_date,
        probation_end_date=employee_row.probation_end_date,
        termination_date=employee_row.termination_date,
        termination_reason=(
            TerminationReason(employee_row.termination_reason)
            if employee_row.termination_reason
            else None
        ),
        position_id=employee_row.position_id,
        manager_employee_id=employee_row.manager_employee_id,
        contracts=tuple(contract_to_domain(row) for row in contract_rows),
    )


def employee_to_row(employee: Employee) -> dict[str, Any]:
    current = employee.current_contract
    return {
        "id": employee.id,
        "organization_id": employee.organization_id,
        "person_id": employee.person_id,
        "employee_no": employee.employee_no,
        "org_unit_id": employee.org_unit_id,
        "position_id": employee.position_id,
        "manager_employee_id": employee.manager_employee_id,
        "status": employee.status.value,
        "hire_date": employee.hire_date,
        "probation_start_date": employee.probation_start_date,
        "probation_end_date": employee.probation_end_date,
        "termination_date": employee.termination_date,
        "termination_reason": employee.termination_reason.value
        if employee.termination_reason
        else None,
        "fte": employee.fte.value,
        "schedule_id": employee.schedule_id,
        "current_contract_id": current.id if current else None,
        "version": employee.version,
    }


def contract_to_row(contract: EmploymentContract) -> dict[str, Any]:
    return {
        "id": contract.id,
        "organization_id": contract.organization_id,
        "employee_id": contract.employee_id,
        "contract_no": contract.contract_no,
        "contract_type": contract.contract_type,
        "term_type": contract.term_type.value,
        "start_date": contract.start_date,
        "end_date": contract.end_date,
        "probation_applies": contract.probation_applies,
        "probation_months": contract.probation_months,
        "probation_end_date": contract.probation_end_date,
        "weekly_hours": contract.weekly_hours,
        "fte": contract.fte.value,
        "gross_salary": contract.gross_salary.amount,
        "currency": contract.gross_salary.currency,
        "signed_at": contract.signed_at,
        "effective_from": contract.effective_from,
        "effective_to": contract.effective_to,
        "terminated_at": contract.terminated_at,
        "termination_reason": contract.termination_reason,
        "is_current": contract.is_current,
        "version": contract.version,
    }
