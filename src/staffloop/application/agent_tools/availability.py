"""`check_availability` and `suggest_alternatives` read-only tools (SPEC/12)."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date
from decimal import Decimal
from typing import Any, Literal, cast
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from staffloop.application.absences.facts import (
    AssembledFacts,
    LeaveFactsAssembler,
    LeaveRequestInput,
)
from staffloop.application.absences.ports import PolicyCatalogue, RequestUnitOfWork
from staffloop.application.agent_tools.contracts import (
    AgentTool,
    ToolContext,
    ToolOutcome,
    validation_error,
)
from staffloop.application.ports.identity import ApplicationError, UnitOfWorkFactory
from staffloop.core.clock import Clock
from staffloop.domain.absences.absence_type import AbsenceCode, AbsenceUnit
from staffloop.domain.identity_access.access import AuthorizationDenied


class RangeInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    start_date: date
    end_date: date

    @model_validator(mode="after")
    def _ordered(self) -> RangeInput:
        if self.end_date < self.start_date:
            raise ValueError("end_date must not be before start_date")
        return self


class CheckAvailabilityInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    date_range: RangeInput
    absence_type: AbsenceCode = AbsenceCode.ANNUAL
    unit: AbsenceUnit | None = None
    org_unit_id: UUID | None = None
    employee_ids: list[UUID] | None = Field(default=None, max_length=20)
    include_alternatives: bool = True
    limit: int = Field(default=3, ge=1, le=3)


class AlternativeConstraints(BaseModel):
    model_config = ConfigDict(extra="forbid")

    max_shift_days: int | None = Field(default=None, ge=0, le=60)
    min_duration_days: int | None = Field(default=None, ge=1)
    prefer_direction: Literal["earlier", "later", "nearest"] | None = None


class SuggestAlternativesInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    absence_type: AbsenceCode
    date_range: RangeInput
    unit: AbsenceUnit | None = None
    employee_id: UUID | None = None
    org_unit_id: UUID | None = None
    constraints: AlternativeConstraints | None = None
    limit: int = Field(default=3, ge=1, le=3)


class _AvailabilityTool(AgentTool):
    two_phase = False

    def __init__(
        self, uow_factory: UnitOfWorkFactory, *, clock: Clock, policies: PolicyCatalogue
    ) -> None:
        self._uow_factory = uow_factory
        self._clock = clock
        self._policies = policies

    def _target_employee(self, context: ToolContext, requested: UUID | None) -> UUID:
        profile = context.principal.profile
        target = requested or profile.employee_id
        if target is None:
            raise ApplicationError("not_found", status=404)
        scopes = profile.grant().scopes
        if target != profile.employee_id:
            allowed = bool({"hr", "director"} & scopes)
            if not allowed and "manager" in scopes:
                with self._uow_factory() as uow:
                    employee = uow.directory.employee(target)
                    if employee is not None and profile.org_unit_ids:
                        subtree: set[Any] = set()
                        for unit in profile.org_unit_ids:
                            subtree.update(uow.directory.subtree_unit_ids(unit))
                        allowed = employee.org_unit_id in subtree
            if not allowed:
                raise AuthorizationDenied("forbidden")
        return target

    def _assemble(
        self,
        *,
        employee_id: UUID,
        requester_user_id: UUID,
        absence_type: AbsenceCode,
        unit: AbsenceUnit | None,
        starts_on: date,
        ends_on: date,
    ) -> AssembledFacts:
        now = self._clock.now()
        with self._uow_factory() as raw_uow:
            uow = cast(RequestUnitOfWork, raw_uow)
            profile = uow.directory.load_profile(requester_user_id, now=now)
            if profile is None:
                raise ApplicationError("not_found", status=404)
            absence = uow.absence_types.get_by_code(profile.organization_id, absence_type.value)
            if absence is None or not absence.is_active:
                raise ApplicationError("not_eligible", status=422)
            absence_type_id = uow.request_read.absence_type_id(
                profile.organization_id, absence_type.value
            )
            if absence_type_id is None:
                raise ApplicationError("not_eligible", status=422)
            chosen_unit = unit or absence.unit
            assembled = LeaveFactsAssembler(uow.request_read).assemble(
                LeaveRequestInput(
                    request_id=UUID(int=0),
                    employee_id=employee_id,
                    requester_user_id=requester_user_id,
                    absence_type_id=absence_type_id,
                    absence_type=absence,
                    starts_on=starts_on,
                    ends_on=ends_on,
                    unit=chosen_unit,
                    submitted_at=now,
                ),
                policy_documents=self._policies.documents(),
            )
        return assembled


class CheckAvailabilityTool(_AvailabilityTool):
    """Calendar, holiday, coverage, blackout and alternative view for one range."""

    name = "check_availability"
    version = "1.0"
    scope_groups = (
        frozenset({"employee"}),
        frozenset({"manager"}),
        frozenset({"hr"}),
        frozenset({"director"}),
    )
    rate_limit = (120, 60)

    def validate(self, arguments: Mapping[str, Any]) -> CheckAvailabilityInput:
        try:
            return CheckAvailabilityInput.model_validate(dict(arguments))
        except ValidationError as error:
            raise validation_error("check_availability arguments") from error

    def read(self, context: ToolContext, arguments: CheckAvailabilityInput) -> ToolOutcome:
        target = self._target_employee(
            context,
            arguments.employee_ids[0] if arguments.employee_ids else None,
        )
        facts = self._assemble(
            employee_id=target,
            requester_user_id=context.principal.profile.user_id,
            absence_type=arguments.absence_type,
            unit=arguments.unit,
            starts_on=arguments.date_range.start_date,
            ends_on=arguments.date_range.end_date,
        )
        coverage = facts.data.coverage.result
        status = (
            "uncovered" if not coverage.ok else ("at_risk" if coverage.soft_alerts else "covered")
        )
        blackouts = [
            {
                "id": str(item.id),
                "start_date": item.starts_on.isoformat(),
                "end_date": item.ends_on.isoformat(),
                "reason_code": item.reason_code,
                "absence_types": sorted(code.value for code in item.absence_types),
                "blocks_auto_approve": item.blocks_auto_approve,
                "allows_exceptions": item.allows_exceptions,
            }
            for item in facts.data.blackouts
        ]
        conflicts: list[dict[str, Any]] = []
        if not coverage.ok:
            conflicts.append(
                {
                    "code": "coverage_shortfall",
                    "required": coverage.required_staff,
                    "available": coverage.present_staff,
                    "gap": coverage.shortfall,
                }
            )
        if blackouts:
            conflicts.append({"code": "blackout", "count": len(blackouts)})
        alternatives = (
            [dict(item) for item in facts.alternatives.items][: arguments.limit]
            if arguments.include_alternatives
            else []
        )
        return ToolOutcome(
            result={
                "date_range": {
                    "start_date": arguments.date_range.start_date.isoformat(),
                    "end_date": arguments.date_range.end_date.isoformat(),
                },
                "timezone": "Europe/Chisinau",
                "calendar_days": facts.duration.calendar_days,
                "working_days": facts.duration.working_days,
                "holidays": [
                    {"date": holiday.isoformat()} for holiday in facts.duration.holiday_dates
                ],
                "coverage": {
                    "required": coverage.required_staff,
                    "available": coverage.present_staff,
                    "gap": coverage.shortfall,
                    "status": status,
                },
                "coverage_by_unit": [],
                "blackouts": blackouts,
                "conflicts": conflicts,
                "alternatives": alternatives,
                "policy_id": facts.policy.policy_id,
                "policy_version": facts.policy.version,
            }
        )

    def preview(self, context: ToolContext, arguments: Any) -> Any:
        raise ApplicationError("state_conflict", status=409)

    def execute(self, context: ToolContext, arguments: Any) -> Any:
        raise ApplicationError("state_conflict", status=409)


class SuggestAlternativesTool(_AvailabilityTool):
    """Deterministic, ranked alternative windows for a requested range."""

    name = "suggest_alternatives"
    version = "1.0"
    scope_groups = (
        frozenset({"employee"}),
        frozenset({"manager"}),
        frozenset({"hr"}),
    )
    rate_limit = (60, 60)

    def validate(self, arguments: Mapping[str, Any]) -> SuggestAlternativesInput:
        try:
            return SuggestAlternativesInput.model_validate(dict(arguments))
        except ValidationError as error:
            raise validation_error("suggest_alternatives arguments") from error

    def read(self, context: ToolContext, arguments: SuggestAlternativesInput) -> ToolOutcome:
        target = self._target_employee(context, arguments.employee_id)
        facts = self._assemble(
            employee_id=target,
            requester_user_id=context.principal.profile.user_id,
            absence_type=arguments.absence_type,
            unit=arguments.unit,
            starts_on=arguments.date_range.start_date,
            ends_on=arguments.date_range.end_date,
        )
        constraints = arguments.constraints
        available = facts.data.balance.available_days if facts.data.balance else Decimal("0")
        alternatives: list[dict[str, Any]] = []
        for item in facts.alternatives.items:
            charge = Decimal(str(item["charged_amount"]))
            distance = int(str(item["distance_days"]))
            if (
                constraints
                and constraints.max_shift_days is not None
                and distance > constraints.max_shift_days
            ):
                continue
            if (
                constraints
                and constraints.min_duration_days is not None
                and charge < constraints.min_duration_days
            ):
                continue
            slack = int(str(item["coverage_slack"]))
            alternatives.append(
                {
                    "rank": int(str(item["rank"])),
                    "date_range": {
                        "start_date": str(item["start_on"]),
                        "end_date": str(item["end_on"]),
                    },
                    "days": float(charge),
                    "score": float(slack),
                    "coverage_status": (
                        "covered" if slack > 0 else ("at_risk" if slack == 0 else "uncovered")
                    ),
                    "balance_after": float(available - charge),
                    "reasons": [str(item["reason_code"])] if item.get("reason_code") else [],
                }
            )
            if len(alternatives) >= arguments.limit:
                break
        return ToolOutcome(
            result={
                "requested_range": {
                    "start_date": arguments.date_range.start_date.isoformat(),
                    "end_date": arguments.date_range.end_date.isoformat(),
                },
                "alternatives": alternatives,
                "policy_id": facts.policy.policy_id,
                "policy_version": facts.policy.version,
                "deterministic": True,
            }
        )

    def preview(self, context: ToolContext, arguments: Any) -> Any:
        raise ApplicationError("state_conflict", status=409)

    def execute(self, context: ToolContext, arguments: Any) -> Any:
        raise ApplicationError("state_conflict", status=409)
