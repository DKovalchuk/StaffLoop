"""Employment contract (CIM) entity.

The contract is a member of the Employee aggregate; it carries the legal terms and the
current-flag used by the employee. Business rules are validated here and in the policy
engine, not in the database.
"""

from __future__ import annotations

import calendar
from dataclasses import dataclass, replace
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from uuid import UUID

from staffloop.domain.shared.errors import InvariantViolation
from staffloop.domain.shared.value_objects import Fte, Money


class ContractTerm(StrEnum):
    INDEFINITE = "indefinite"
    FIXED_TERM = "fixed_term"


def _plus_months(value: date, months: int) -> date:
    total = value.month - 1 + months
    year = value.year + total // 12
    month = total % 12 + 1
    day = min(value.day, calendar.monthrange(year, month)[1])
    return date(year, month, day)


@dataclass(frozen=True, slots=True, kw_only=True)
class EmploymentContract:
    """Immutable contract snapshot; changes create a new version."""

    id: UUID
    organization_id: UUID
    employee_id: UUID
    contract_no: str
    contract_type: str
    term_type: ContractTerm
    start_date: date
    end_date: date | None
    probation_applies: bool
    probation_months: Decimal | None
    probation_end_date: date | None
    weekly_hours: Decimal
    fte: Fte
    gross_salary: Money
    signed_at: datetime | None
    effective_from: date
    effective_to: date | None
    terminated_at: date | None
    termination_reason: str | None
    is_current: bool
    version: int = 0

    def __post_init__(self) -> None:
        if self.contract_type != "cim":
            raise InvariantViolation(
                "contract.type.unsupported",
                details={"contract_type": self.contract_type},
            )
        if self.term_type is ContractTerm.FIXED_TERM and self.end_date is None:
            raise InvariantViolation("contract.fixed_term.end_date_required")
        if self.term_type is ContractTerm.INDEFINITE and self.end_date is not None:
            raise InvariantViolation("contract.indefinite.end_date_forbidden")
        if self.end_date is not None and self.end_date <= self.start_date:
            raise InvariantViolation("contract.end_date.not_after_start")
        if self.effective_to is not None and self.effective_to <= self.effective_from:
            raise InvariantViolation("contract.effective_to.not_after_start")
        if self.weekly_hours < 0:
            raise InvariantViolation("contract.weekly_hours.negative")
        if self.probation_applies:
            if self.probation_months is None or self.probation_months > Decimal("6"):
                raise InvariantViolation("contract.probation.too_long")
            if self.probation_end_date is None:
                raise InvariantViolation("contract.probation.end_date_required")
            if self.probation_end_date > _plus_months(self.start_date, 6):
                raise InvariantViolation("contract.probation.too_long")
            if self.probation_end_date < self.start_date:
                raise InvariantViolation("contract.probation.end_before_start")
        if self.signed_at is not None and self.signed_at.tzinfo is None:
            raise InvariantViolation("contract.signed_at.naive")
        if self.terminated_at is not None and self.terminated_at < self.start_date:
            raise InvariantViolation("contract.terminated_before_start")
        if self.terminated_at is not None and not self.termination_reason:
            raise InvariantViolation("contract.termination_reason.required")

    def terminate(self, *, on: date, reason: str) -> EmploymentContract:
        """Mark the contract terminated and not current."""
        if on < self.start_date:
            raise InvariantViolation("contract.terminated_before_start")
        return replace(
            self,
            terminated_at=on,
            termination_reason=reason,
            is_current=False,
            version=self.version + 1,
        )

    def mark_not_current(self) -> EmploymentContract:
        if not self.is_current:
            return self
        return replace(self, is_current=False, version=self.version + 1)
