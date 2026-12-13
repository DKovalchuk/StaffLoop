"""Employee aggregate: lifecycle, contract consistency, domain events."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from enum import StrEnum
from uuid import UUID

from staffloop.domain.people.contract import EmploymentContract
from staffloop.domain.shared.entity import AggregateRoot
from staffloop.domain.shared.errors import InvalidTransition, InvariantViolation
from staffloop.domain.shared.events import DomainEvent
from staffloop.domain.shared.ids import new_id
from staffloop.domain.shared.value_objects import Fte


class EmployeeStatus(StrEnum):
    ACTIVE = "active"
    ON_LEAVE = "on_leave"
    LEAVING = "leaving"
    TERMINATED = "terminated"
    ALUMNI = "alumni"


class TerminationReason(StrEnum):
    RESIGNATION = "resignation"
    MUTUAL_AGREEMENT = "mutual_agreement"
    FIXED_TERM_END = "fixed_term_end"
    PROBATION_FAIL = "probation_fail"
    DISMISSAL = "dismissal"
    OTHER = "other"


@dataclass(eq=False, kw_only=True)
class Employee(AggregateRoot[UUID]):
    """Employment lifecycle aggregate root."""

    organization_id: UUID
    person_id: UUID
    employee_no: str
    org_unit_id: UUID
    schedule_id: UUID
    hire_date: date
    fte: Fte
    status: EmployeeStatus
    probation_start_date: date | None = None
    probation_end_date: date | None = None
    termination_date: date | None = None
    termination_reason: TerminationReason | None = None
    position_id: UUID | None = None
    manager_employee_id: UUID | None = None
    contracts: tuple[EmploymentContract, ...] = field(default_factory=tuple)

    def __post_init__(self) -> None:
        if self.manager_employee_id is not None and self.manager_employee_id == self.id:
            raise InvariantViolation("employee.manager.self")
        if self.termination_date is not None and self.termination_date < self.hire_date:
            raise InvariantViolation("employee.termination.before_hire")
        if (
            self.status in {EmployeeStatus.TERMINATED, EmployeeStatus.ALUMNI}
            and self.termination_date is None
        ):
            raise InvariantViolation("employee.termination_date.required")
        if self.probation_end_date is not None and self.probation_end_date < self.hire_date:
            raise InvariantViolation("employee.probation.end_before_hire")
        if sum(1 for contract in self.contracts if contract.is_current) > 1:
            raise InvariantViolation("employee.contracts.multiple_current")
        current = self.current_contract
        if current is not None and current.fte != self.fte:
            raise InvariantViolation("employee.contracts.fte_mismatch")

    @classmethod
    def hire(
        cls,
        *,
        employee_id: UUID,
        organization_id: UUID,
        person_id: UUID,
        employee_no: str,
        org_unit_id: UUID,
        schedule_id: UUID,
        hire_date: date,
        fte: Fte,
        contract: EmploymentContract,
        now: datetime,
        position_id: UUID | None = None,
        manager_employee_id: UUID | None = None,
    ) -> Employee:
        if manager_employee_id == employee_id:
            raise InvariantViolation("employee.manager.self")
        if contract.employee_id != employee_id:
            raise InvariantViolation("employee.contracts.belongs_to_another_employee")
        if not contract.is_current:
            raise InvariantViolation("employee.contracts.first_must_be_current")
        if contract.fte != fte:
            raise InvariantViolation("employee.contracts.fte_mismatch")

        employee = cls(
            id=employee_id,
            organization_id=organization_id,
            person_id=person_id,
            employee_no=employee_no,
            org_unit_id=org_unit_id,
            schedule_id=schedule_id,
            hire_date=hire_date,
            fte=fte,
            status=EmployeeStatus.ACTIVE,
            probation_start_date=hire_date if contract.probation_applies else None,
            probation_end_date=contract.probation_end_date,
            position_id=position_id,
            manager_employee_id=manager_employee_id,
            contracts=(contract,),
        )
        employee._record_event("employee.hired", now, contract_id=str(contract.id))
        return employee

    @property
    def current_contract(self) -> EmploymentContract | None:
        for contract in reversed(self.contracts):
            if contract.is_current:
                return contract
        return None

    def start_leave(self, *, now: datetime) -> None:
        self._require(EmployeeStatus.ACTIVE, "employee.leave.start")
        self.status = EmployeeStatus.ON_LEAVE
        self._record_event("employee.leave_started", now)

    def return_from_leave(self, *, now: datetime) -> None:
        self._require(EmployeeStatus.ON_LEAVE, "employee.leave.return")
        self.status = EmployeeStatus.ACTIVE
        self._record_event("employee.leave_ended", now)

    def begin_offboarding(self, *, now: datetime) -> None:
        self._require(
            {EmployeeStatus.ACTIVE, EmployeeStatus.ON_LEAVE}, "employee.offboarding.start"
        )
        self.status = EmployeeStatus.LEAVING
        self._record_event("employee.leaving_started", now)

    def cancel_offboarding(self, *, now: datetime) -> None:
        """A withdrawal inside the legal window returns the employee to active."""
        self._require(EmployeeStatus.LEAVING, "employee.offboarding.cancel")
        self.status = EmployeeStatus.ACTIVE
        self._record_event("employee.leaving_cancelled", now)

    def terminate(self, *, now: datetime, on: date, reason: TerminationReason) -> None:
        self._require(EmployeeStatus.LEAVING, "employee.terminate")
        if on < self.hire_date:
            raise InvariantViolation("employee.termination.before_hire")
        self.status = EmployeeStatus.TERMINATED
        self.termination_date = on
        self.termination_reason = reason
        self.contracts = tuple(
            contract.terminate(on=on, reason=reason.value) if contract.is_current else contract
            for contract in self.contracts
        )
        self._record_event("employee.terminated", now, reason=reason.value, on=on.isoformat())

    def terminate_immediately(self, *, now: datetime, on: date, reason: TerminationReason) -> None:
        """Probation failure or dismissal: leave the employment without a notice period."""
        self._require(
            {EmployeeStatus.ACTIVE, EmployeeStatus.ON_LEAVE},
            "employee.terminate_immediately",
        )
        if reason not in {TerminationReason.PROBATION_FAIL, TerminationReason.DISMISSAL}:
            raise InvariantViolation("employee.terminate_immediately.reason")
        if on < self.hire_date:
            raise InvariantViolation("employee.termination.before_hire")
        self.status = EmployeeStatus.TERMINATED
        self.termination_date = on
        self.termination_reason = reason
        self.contracts = tuple(
            contract.terminate(on=on, reason=reason.value) if contract.is_current else contract
            for contract in self.contracts
        )
        self._record_event(
            "employee.terminated", now, reason=reason.value, on=on.isoformat(), immediate=True
        )

    def archive_as_alumni(self, *, now: datetime) -> None:
        self._require(EmployeeStatus.TERMINATED, "employee.alumni")
        self.status = EmployeeStatus.ALUMNI
        self._record_event("employee.alumni", now)

    def add_contract(self, contract: EmploymentContract, *, now: datetime) -> None:
        if contract.employee_id != self.id:
            raise InvariantViolation("employee.contracts.belongs_to_another_employee")
        if contract.fte != self.fte:
            raise InvariantViolation("employee.contracts.fte_mismatch")
        if contract.is_current:
            self.contracts = tuple(item.mark_not_current() for item in self.contracts)
        self.contracts = (*self.contracts, contract)
        self._touch()
        self.record(self._event("employee.contract_added", now, contract_id=str(contract.id)))

    def _require(
        self,
        allowed: EmployeeStatus | set[EmployeeStatus],
        code: str,
    ) -> None:
        allowed_set = allowed if isinstance(allowed, set) else {allowed}
        if self.status not in allowed_set:
            raise InvalidTransition(
                code,
                details={"status": self.status.value},
            )

    def _touch(self) -> None:
        self.version += 1

    def _record_event(self, event_type: str, now: datetime, **payload: object) -> None:
        self._touch()
        self.record(self._event(event_type, now, **payload))

    def _event(self, event_type: str, now: datetime, **payload: object) -> DomainEvent:
        return DomainEvent(
            event_id=new_id(),
            event_type=event_type,
            event_version=1,
            occurred_at=now,
            aggregate_type="employee",
            aggregate_id=self.id,
            aggregate_version=self.version,
            actor_type="system",
            payload=dict(payload),
        )

    @classmethod
    def reconstitute(cls, **values: object) -> Employee:
        """Rebuild from persistence without emitting events."""
        return cls(**values)  # type: ignore[arg-type]
