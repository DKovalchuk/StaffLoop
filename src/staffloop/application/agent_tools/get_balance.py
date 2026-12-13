"""`get_balance` read-only tool (SPEC/12)."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date
from decimal import Decimal
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, ValidationError

from staffloop.application.agent_tools.contracts import (
    AgentTool,
    ToolContext,
    ToolOutcome,
    validation_error,
)
from staffloop.application.ports.identity import ApplicationError, UnitOfWorkFactory
from staffloop.core.clock import Clock
from staffloop.domain.absences.absence_type import AbsenceCode
from staffloop.domain.identity_access.access import AuthorizationDenied


class GetBalanceInput(BaseModel):
    """Input schema of the `get_balance` tool."""

    model_config = ConfigDict(extra="forbid")

    employee_id: UUID | None = None
    absence_type: AbsenceCode = AbsenceCode.ANNUAL
    as_of: date | None = None


class GetBalanceTool(AgentTool):
    """Server-computed balances for the subject, a team member or the company."""

    name = "get_balance"
    version = "1.0"
    two_phase = False
    scope_groups = (
        frozenset({"employee"}),
        frozenset({"manager"}),
        frozenset({"hr"}),
        frozenset({"director"}),
    )
    rate_limit = (120, 60)

    def __init__(self, uow_factory: UnitOfWorkFactory, *, clock: Clock) -> None:
        self._uow_factory = uow_factory
        self._clock = clock

    def validate(self, arguments: Mapping[str, Any]) -> GetBalanceInput:
        try:
            return GetBalanceInput.model_validate(dict(arguments))
        except ValidationError as error:
            raise validation_error("get_balance arguments") from error

    def read(self, context: ToolContext, arguments: GetBalanceInput) -> ToolOutcome:
        profile = context.principal.profile
        scopes = profile.grant().scopes
        target_employee = arguments.employee_id or profile.employee_id
        if target_employee is None:
            raise ApplicationError("not_found", status=404)
        as_of = arguments.as_of or self._clock.today()
        with self._uow_factory() as uow:
            if target_employee != profile.employee_id:
                allowed = False
                if {"hr", "director"} & scopes:
                    allowed = True
                elif "manager" in scopes:
                    target = uow.directory.employee(target_employee)
                    if target is not None and profile.org_unit_ids:
                        subtree: set[Any] = set()
                        for unit in profile.org_unit_ids:
                            subtree.update(uow.directory.subtree_unit_ids(unit))
                        allowed = target.org_unit_id in subtree
                if not allowed:
                    raise AuthorizationDenied("forbidden")
            rows = uow.agent_read.employee_balances(
                organization_id=profile.organization_id,
                employee_id=target_employee,
                period_year=as_of.year,
            )
        balances = [
            _balance_view(row)
            for row in rows
            if row["absence_type"] == arguments.absence_type.value
        ]
        return ToolOutcome(
            result={
                "employee_id": str(target_employee),
                "as_of": as_of.isoformat(),
                "balances": balances,
                "policy_id": "accrual",
                "policy_version": 1,
                "source": "leave_balances",
            }
        )

    def preview(self, context: ToolContext, arguments: Any) -> Any:
        raise ApplicationError("state_conflict", status=409)

    def execute(self, context: ToolContext, arguments: Any) -> Any:
        raise ApplicationError("state_conflict", status=409)


def _balance_view(row: Mapping[str, Any]) -> dict[str, Any]:
    total = (
        Decimal(str(row["entitlement_days"]))
        + Decimal(str(row["carried_over_days"]))
        + Decimal(str(row["adjustment_days"]))
    )
    used = Decimal(str(row["used_days"]))
    reserved = Decimal(str(row["pending_days"]))
    available = total - used - reserved
    return {
        "absence_type": row["absence_type"],
        "unit": row["unit"],
        "entitled": float(total),
        "accrued": float(total),
        "used": float(used),
        "reserved": float(reserved),
        "available": float(available),
        "next_accrual_date": None,
    }
