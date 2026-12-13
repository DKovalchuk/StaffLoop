"""``get_offboarding_status`` read tool.

The tool composes the T09 read use cases and applies the caller-scope projection: self,
HR/director, or the assigned task owner (only their tasks, no compensation data, D-54).
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, cast
from uuid import UUID

from pydantic import BaseModel, ConfigDict, ValidationError, model_validator

from staffloop.application.agent_tools.contracts import (
    AgentTool,
    ToolContext,
    ToolOutcome,
    validation_error,
)
from staffloop.application.offboarding import ReadMyOffboardingCase, ReadOffboardingBoard
from staffloop.application.offboarding.ports import (
    OffboardingUnitOfWork,
    OffboardingUnitOfWorkFactory,
)
from staffloop.application.offboarding.views import offboarding_case_view
from staffloop.application.ports.identity import AccessProfile, ApplicationError
from staffloop.core.clock import Clock
from staffloop.domain.offboarding.case import OffboardingCase

_JSON = Mapping[str, Any]


class GetOffboardingStatusInput(BaseModel):
    """SPEC/12 input_schema: exactly one of the two case selectors."""

    model_config = ConfigDict(extra="forbid")

    offboarding_case_id: UUID | None = None
    employee_id: UUID | None = None
    include_checklist: bool = True

    @model_validator(mode="after")
    def _selector(self) -> GetOffboardingStatusInput:
        if (self.offboarding_case_id is None) == (self.employee_id is None):
            raise ValueError("exactly one of offboarding_case_id or employee_id is required")
        return self


class GetOffboardingStatusTool(AgentTool):
    """Read-only case status with self / HR / director / assigned-task-owner scoping."""

    name = "get_offboarding_status"
    version = "1.0"
    two_phase = False
    scope_groups = (
        frozenset({"employee"}),
        frozenset({"hr"}),
        frozenset({"director"}),
        frozenset({"task_owner"}),
    )
    rate_limit = (60, 60)

    def __init__(self, uow_factory: OffboardingUnitOfWorkFactory, *, clock: Clock) -> None:
        self._uow_factory = uow_factory
        self._clock = clock

    def validate(self, arguments: Mapping[str, Any]) -> GetOffboardingStatusInput:
        try:
            return GetOffboardingStatusInput.model_validate(dict(arguments))
        except ValidationError as error:
            raise validation_error("get_offboarding_status arguments") from error

    def preview(self, context: ToolContext, arguments: Any) -> Any:
        raise ApplicationError("state_conflict", status=409)

    def execute(self, context: ToolContext, arguments: Any) -> Any:
        raise ApplicationError("state_conflict", status=409)

    def read(self, context: ToolContext, arguments: GetOffboardingStatusInput) -> ToolOutcome:
        profile = context.principal.profile
        scopes = profile.grant().scopes
        company_wide = _company_wide(profile, scopes)
        is_task_owner = "task_owner" in context.principal.token.scopes
        with self._uow_factory() as uow:
            case = _resolve_case(uow, profile, arguments)
        if (
            "employee" in scopes
            and profile.employee_id is not None
            and case.employee_id == profile.employee_id
        ):
            row = ReadMyOffboardingCase(self._uow_factory, clock=self._clock).execute(
                actor_user_id=profile.user_id, case_id=case.id
            )
            return self._outcome(row, scoped=False, include_checklist=arguments.include_checklist)
        if not company_wide:
            if not is_task_owner:
                if arguments.employee_id is not None:
                    raise ApplicationError("forbidden", status=403)
                raise ApplicationError("not_found", status=404)
            mine = {str(task.id) for task in case.tasks if task.assigned_user_id == profile.user_id}
            if not mine:
                if arguments.employee_id is not None:
                    raise ApplicationError("forbidden", status=403)
                raise ApplicationError("not_found", status=404)
            with self._uow_factory() as uow:
                pending = uow.offboarding.pending_request_count(case.employee_id)
            row = offboarding_case_view(case, pending_requests=pending)
            for item in cast("list[dict[str, Any]]", row["checklist"]):
                item["is_mine"] = item["id"] in mine
            return self._outcome(row, scoped=True, include_checklist=arguments.include_checklist)
        board = ReadOffboardingBoard(self._uow_factory, clock=self._clock).execute(
            actor_user_id=profile.user_id,
            employee_id=case.employee_id,
            page_size=100,
        )
        items = cast("list[_JSON]", board["items"])
        case_row = next((item for item in items if item.get("id") == str(case.id)), None)
        if case_row is None:
            raise ApplicationError("not_found", status=404)
        return self._outcome(
            case_row,
            scoped=not company_wide,
            include_checklist=arguments.include_checklist,
        )

    @staticmethod
    def _outcome(row: Mapping[str, Any], *, scoped: bool, include_checklist: bool) -> ToolOutcome:
        checklist = cast("list[_JSON]", row.get("checklist") or [])
        visible = [task for task in checklist if not scoped or task.get("is_mine")]
        tasks = (
            [
                {
                    "id": task["id"],
                    "task_type": task["task_type"],
                    "title": task["title"],
                    "status": task["status"],
                    "assigned_user_id": task["assigned_user_id"],
                    "due_at": task["due_at"],
                    "sequence": task["sequence"],
                }
                for task in visible
            ]
            if include_checklist
            else []
        )
        result = {
            "offboarding_case_id": row["id"],
            "employee_id": row["employee_id"],
            "trigger": row["trigger"],
            "status": row["status"],
            "notice": row["notice"],
            "last_working_day": row["last_working_day"],
            "access_revocation_date": row["access_revocation_date"],
            "compensation": {} if scoped else row.get("compensation", {}),
            "checklist": tasks,
            "pending_requests": row["pending_requests"],
            "version": row["version"],
        }
        return ToolOutcome(
            result=result,
            entity_type="offboarding_case",
            entity_id=UUID(str(row["id"])),
        )


def _resolve_case(
    uow: OffboardingUnitOfWork,
    profile: AccessProfile,
    arguments: GetOffboardingStatusInput,
) -> OffboardingCase:
    if arguments.offboarding_case_id is not None:
        case = uow.offboarding.get(arguments.offboarding_case_id)
        if case is None or case.organization_id != profile.organization_id:
            raise ApplicationError("not_found", status=404)
        return case
    assert arguments.employee_id is not None
    cases = uow.offboarding.list_for_organization(
        profile.organization_id,
        employee_id=arguments.employee_id,
        page=1,
        page_size=1,
    )
    if not cases:
        raise ApplicationError("not_found", status=404)
    return cases[0]


def _company_wide(profile: AccessProfile, scopes: frozenset[str]) -> bool:
    """HR/director scope plus the T09 ``offboarding.read`` permission (or HR delegation)."""
    if not {"hr", "director"} & scopes or "offboarding.read" not in profile.permissions:
        return False
    if "hr" in profile.role_codes:
        return True
    return any(
        grant.scope in {"all", "offboarding"} and "offboarding.read" in grant.permissions
        for grant in profile.delegated_grants
    )
