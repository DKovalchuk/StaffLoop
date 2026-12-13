"""Offboarding agent tools: initiate_resignation, complete_task, get_offboarding_status.

The mutating tools reuse the T09 use cases for both the side-effect-free preview and the
transactional confirm (D-44); the gateway owns the confirm token, the tool audit and the
idempotent replay envelope. ``get_offboarding_status`` composes the T09 read use cases and
applies the caller-scope projection: self, HR/director, or the assigned task owner (no
compensation data, D-54).
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date
from typing import Any, Literal, cast
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from staffloop.application.agent_tools.canonical import preview_digest, sha256_hex
from staffloop.application.agent_tools.contracts import (
    AgentTool,
    ToolContext,
    ToolOutcome,
    ToolPreview,
    derived_idempotency_key,
    validation_error,
)
from staffloop.application.offboarding import (
    CompleteOffboardingTask,
    ReadMyOffboardingCase,
    ReadOffboardingBoard,
    SubmitResignation,
)
from staffloop.application.offboarding.ports import (
    OffboardingUnitOfWork,
    OffboardingUnitOfWorkFactory,
)
from staffloop.application.offboarding.views import offboarding_case_view
from staffloop.application.ports.hiring import CalendarProvider
from staffloop.application.ports.identity import AccessProfile, ApplicationError
from staffloop.core.clock import Clock
from staffloop.domain.availability.calendar import HolidayCalendar
from staffloop.domain.offboarding.case import OffboardingCase

_JSON = Mapping[str, Any]


class InitiateResignationInput(BaseModel):
    """SPEC/12 input_schema for initiate_resignation."""

    model_config = ConfigDict(extra="forbid")

    employee_id: UUID | None = None
    resignation_date: date
    ground: Literal["standard", "art_85_2"]
    reason: str | None = Field(default=None, max_length=1000)
    requested_last_working_day: date | None = None
    handover_note: str | None = Field(default=None, max_length=2000)
    locale: Literal["ru", "ro", "en"] | None = None

    @model_validator(mode="after")
    def _dates_ordered(self) -> InitiateResignationInput:
        if (
            self.requested_last_working_day is not None
            and self.requested_last_working_day < self.resignation_date
        ):
            raise ValueError("requested_last_working_day must not be before resignation_date")
        return self


class TaskEvidenceInput(BaseModel):
    """SPEC/12 evidence object; the shape mirrors the human API route."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["note", "document", "signature"]
    document_id: UUID | None = None
    note: str | None = Field(default=None, max_length=2000)

    @model_validator(mode="after")
    def _evidence_shape(self) -> TaskEvidenceInput:
        if self.kind == "note" and not (self.note or "").strip():
            raise ValueError("note is required when evidence.kind=note")
        if self.kind == "document" and self.document_id is None:
            raise ValueError("document_id is required when evidence.kind=document")
        return self


class CompleteTaskInput(BaseModel):
    """SPEC/12 input_schema for complete_task."""

    model_config = ConfigDict(extra="forbid")

    offboarding_case_id: UUID
    task_id: UUID
    evidence: TaskEvidenceInput
    expected_version: int = Field(ge=0)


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


class _MutationTool(AgentTool):
    """Shared reject behaviour for the read path of a two-phase tool."""

    two_phase = True

    def read(self, context: ToolContext, arguments: Any) -> ToolOutcome:
        raise ApplicationError("state_conflict", status=409)


class InitiateResignationTool(_MutationTool):
    """Two-phase resignation for the token subject; notice is server-computed."""

    name = "initiate_resignation"
    version = "1.0"
    scope_groups = (frozenset({"employee"}),)
    rate_limit = (10, 60)

    def __init__(
        self,
        uow_factory: OffboardingUnitOfWorkFactory,
        *,
        clock: Clock,
        calendars: CalendarProvider,
    ) -> None:
        self._submit = SubmitResignation(uow_factory, clock=clock)
        self._calendars = calendars

    def validate(self, arguments: Mapping[str, Any]) -> InitiateResignationInput:
        try:
            return InitiateResignationInput.model_validate(dict(arguments))
        except ValidationError as error:
            raise validation_error("initiate_resignation arguments") from error

    def preview(self, context: ToolContext, arguments: InitiateResignationInput) -> ToolPreview:
        self._require_self(context, arguments.employee_id)
        payload = self._submit.preview(
            actor_user_id=context.principal.profile.user_id,
            resignation_date=arguments.resignation_date,
            ground=arguments.ground,
            requested_last_working_day=arguments.requested_last_working_day,
            calendars=self._calendars_for(arguments.resignation_date.year),
        )
        return ToolPreview(
            preview=payload,
            preview_hash=preview_digest(preview=payload, policy_version=1),
            policy_version=1,
        )

    def execute(self, context: ToolContext, arguments: InitiateResignationInput) -> ToolOutcome:
        self._require_self(context, arguments.employee_id)
        result = self._submit.execute(
            actor_user_id=context.principal.profile.user_id,
            resignation_date=arguments.resignation_date,
            ground=arguments.ground,
            reason=arguments.reason,
            requested_last_working_day=arguments.requested_last_working_day,
            handover_note=arguments.handover_note,
            locale=arguments.locale,
            calendars=self._calendars_for(arguments.resignation_date.year),
            idempotency_key=derived_idempotency_key(context, self.name) or "",
            request_hash=sha256_hex(arguments.model_dump(mode="json")),
            method="POST",
            path=f"/api/v1/agent/tools/{self.name}",
            request_id=context.request_id,
        )
        body = result.body
        request = cast(_JSON, body["request"])
        case = cast(_JSON, body["offboarding_case"])
        checklist = cast("list[_JSON]", case["checklist"])
        return ToolOutcome(
            result={
                "request_id": request["id"],
                "offboarding_case_id": case["id"],
                "status": "initiated",
                "notice": body["notice"],
                "last_working_day": case["last_working_day"],
                "compensation": body["compensation"],
                "task_ids": [str(task["id"]) for task in checklist],
                "pending_requests": body["pending_requests"],
                "created_at": case["created_at"],
            },
            entity_type="offboarding_case",
            entity_id=UUID(str(case["id"])),
            replayed=result.replayed,
        )

    @staticmethod
    def _require_self(context: ToolContext, requested: UUID | None) -> UUID:
        own = context.principal.profile.employee_id
        if own is None or (requested is not None and requested != own):
            raise ApplicationError("forbidden", status=403)
        return own

    def _calendars_for(self, year: int) -> Mapping[int, HolidayCalendar]:
        return {year: self._calendars(year)}


class CompleteTaskTool(_MutationTool):
    """Two-phase completion of one checklist task assigned to the token subject."""

    name = "complete_task"
    version = "1.0"
    scope_groups = (frozenset({"task_owner"}),)
    rate_limit = (60, 60)

    def __init__(self, uow_factory: OffboardingUnitOfWorkFactory, *, clock: Clock) -> None:
        self._complete = CompleteOffboardingTask(uow_factory, clock=clock)

    def validate(self, arguments: Mapping[str, Any]) -> CompleteTaskInput:
        try:
            return CompleteTaskInput.model_validate(dict(arguments))
        except ValidationError as error:
            raise validation_error("complete_task arguments") from error

    def preview(self, context: ToolContext, arguments: CompleteTaskInput) -> ToolPreview:
        payload = self._complete.preview(
            actor_user_id=context.principal.profile.user_id,
            case_id=arguments.offboarding_case_id,
            task_id=arguments.task_id,
            expected_version=arguments.expected_version,
        )
        return ToolPreview(preview=payload, preview_hash=preview_digest(preview=payload))

    def execute(self, context: ToolContext, arguments: CompleteTaskInput) -> ToolOutcome:
        result = self._complete.execute(
            actor_user_id=context.principal.profile.user_id,
            case_id=arguments.offboarding_case_id,
            task_id=arguments.task_id,
            evidence_kind=arguments.evidence.kind,
            evidence_note=arguments.evidence.note,
            evidence_document_id=arguments.evidence.document_id,
            expected_version=arguments.expected_version,
            idempotency_key=derived_idempotency_key(context, self.name) or "",
            request_hash=sha256_hex(arguments.model_dump(mode="json")),
            method="POST",
            path=f"/api/v1/agent/tools/{self.name}",
            request_id=context.request_id,
        )
        body = result.body
        task = cast(_JSON, body["task"])
        case = cast(_JSON, body["offboarding_case"])
        return ToolOutcome(
            result={
                "task_id": task["id"],
                "task_status": "done",
                "offboarding_case_id": case["id"],
                "case_status": case["status"],
                "remaining_tasks": body["remaining_tasks"],
                "completed_at": task["completed_at"],
            },
            entity_type="lifecycle_task",
            entity_id=UUID(str(task["id"])),
            replayed=result.replayed,
        )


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
