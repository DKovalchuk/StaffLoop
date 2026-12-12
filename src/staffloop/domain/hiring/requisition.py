"""Requisition aggregate: approved hiring demand (SPEC/02 Requisition).

A requisition is open while ``opened_at`` is set and ``closed_at`` is null. Filling it sets
``filled_at`` and ``closed_at`` together; closing without a hire leaves ``filled_at`` null.
The aggregate records lifecycle events; it never reads the clock.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from typing import Any
from uuid import UUID

from staffloop.domain.hiring.events import json_safe
from staffloop.domain.people.contract import ContractTerm
from staffloop.domain.shared.entity import AggregateRoot
from staffloop.domain.shared.errors import InvalidTransition, InvariantViolation
from staffloop.domain.shared.events import DomainEvent
from staffloop.domain.shared.ids import new_id
from staffloop.domain.shared.value_objects import Fte, Money


@dataclass(eq=False, kw_only=True)
class Requisition(AggregateRoot[UUID]):
    """Approved hiring demand for one org unit and one position."""

    organization_id: UUID
    org_unit_id: UUID
    code: str
    title: str
    headcount: int
    term_type: ContractTerm
    fte: Fte
    salary_min: Money
    salary_max: Money
    reason: str
    hiring_manager_employee_id: UUID
    requested_by_user_id: UUID
    target_start_date: date
    created_at: datetime
    updated_at: datetime
    position_id: UUID | None = None
    approved_by_user_id: UUID | None = None
    opened_at: datetime | None = None
    closed_at: datetime | None = None
    filled_at: datetime | None = None

    def __post_init__(self) -> None:
        if not self.code.strip() or not self.title.strip():
            raise InvariantViolation("requisition.text.required")
        if not 1 <= self.headcount <= 10:
            raise InvariantViolation("requisition.headcount.out_of_range")
        if not isinstance(self.term_type, ContractTerm):
            raise InvariantViolation("requisition.term_type.invalid")
        if self.salary_min.currency != self.salary_max.currency:
            raise InvariantViolation("requisition.currency.mismatch")
        if self.salary_max.amount < self.salary_min.amount:
            raise InvariantViolation("requisition.salary_range.inverted")
        if not isinstance(self.target_start_date, date):
            raise InvariantViolation("requisition.target_start_date.invalid")
        if len(self.reason) < 10 or len(self.reason) > 2000:
            raise InvariantViolation("requisition.reason.invalid")
        if self.filled_at is not None and self.closed_at is None:
            raise InvariantViolation("requisition.filled.requires_closed")
        if self.closed_at is not None and self.opened_at is None:
            raise InvariantViolation("requisition.closed.without_open")
        if (
            self.closed_at is not None
            and self.opened_at is not None
            and self.closed_at < self.opened_at
        ):
            raise InvariantViolation("requisition.closed.before_open")

    @property
    def is_open(self) -> bool:
        return self.opened_at is not None and self.closed_at is None

    @classmethod
    def open(
        cls,
        *,
        requisition_id: UUID,
        organization_id: UUID,
        org_unit_id: UUID,
        code: str,
        title: str,
        headcount: int,
        term_type: ContractTerm,
        fte: Fte,
        salary_min: Money,
        salary_max: Money,
        reason: str,
        hiring_manager_employee_id: UUID,
        requested_by_user_id: UUID,
        target_start_date: date,
        now: datetime,
        position_id: UUID | None = None,
        approved_by_user_id: UUID | None = None,
    ) -> Requisition:
        requisition = cls(
            id=requisition_id,
            organization_id=organization_id,
            org_unit_id=org_unit_id,
            position_id=position_id,
            code=code,
            title=title,
            headcount=headcount,
            term_type=term_type,
            fte=fte,
            salary_min=salary_min,
            salary_max=salary_max,
            reason=reason,
            hiring_manager_employee_id=hiring_manager_employee_id,
            requested_by_user_id=requested_by_user_id,
            approved_by_user_id=approved_by_user_id,
            target_start_date=target_start_date,
            opened_at=now,
            created_at=now,
            updated_at=now,
        )
        requisition._record("requisition.opened", now, code=code, headcount=headcount)
        return requisition

    def fill(self, *, now: datetime) -> None:
        if not self.is_open:
            raise InvalidTransition("requisition.fill", details={"is_open": self.is_open})
        self.filled_at = now
        self.closed_at = now
        self.updated_at = now
        self._record("requisition.filled", now)

    def close(self, *, now: datetime) -> None:
        if not self.is_open:
            raise InvalidTransition("requisition.close", details={"is_open": self.is_open})
        self.closed_at = now
        self.updated_at = now
        self._record("requisition.closed", now)

    def _record(self, event_type: str, now: datetime, **payload: Any) -> None:
        self.version += 1
        self.record(
            DomainEvent(
                event_id=new_id(),
                event_type=event_type,
                event_version=1,
                occurred_at=now,
                aggregate_type="requisition",
                aggregate_id=self.id,
                aggregate_version=self.version,
                actor_type="system",
                payload=json_safe(dict(payload)),
            )
        )

    @classmethod
    def reconstitute(cls, **values: Any) -> Requisition:
        return cls(**values)
