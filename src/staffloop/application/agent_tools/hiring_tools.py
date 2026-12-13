"""Hiring agent tools: schedule_interview and submit_scorecard.

The dry-run previews reuse the deterministic interview slot engine and the scoped interview
context; the confirm calls the existing transactional hiring use cases. Offer tools are
omitted until T10 provides the offer/CIM documents (T21).
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime
from typing import Any, Literal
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
from staffloop.application.hiring.pipeline import (
    CreateInterview,
    ProposeInterviewSlots,
    SubmitScorecard,
)
from staffloop.application.hiring.views import interview_context_view
from staffloop.application.ports.hiring import CalendarProvider
from staffloop.application.ports.identity import ApplicationError, UnitOfWorkFactory
from staffloop.core.clock import Clock
from staffloop.domain.hiring.candidate import InterviewMode, ProposedSlot, Recommendation
from staffloop.domain.shared.value_objects import DateRange


class ProposedSlotInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    start_at: datetime
    end_at: datetime
    timezone: Literal["Europe/Chisinau"] = "Europe/Chisinau"

    @model_validator(mode="after")
    def _ordered(self) -> ProposedSlotInput:
        if self.end_at <= self.start_at:
            raise ValueError("end_at must be after start_at")
        return self


class ScheduleInterviewInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    candidate_id: UUID
    requisition_id: UUID
    round: int = Field(default=1, ge=1)
    interviewer_employee_ids: list[UUID] = Field(min_length=2, max_length=3)
    proposed_slots: list[ProposedSlotInput] = Field(min_length=3, max_length=3)
    duration_minutes: int = Field(default=60, ge=15, le=240)
    selected_slot_index: int | None = Field(default=None, ge=0, le=2)
    mode: Literal["onsite", "video"]
    location: str | None = Field(default=None, max_length=200)
    locale: Literal["ru", "ro", "en"] = "ru"


class SubmitScorecardInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    interview_id: UUID
    candidate_id: UUID
    interviewer_user_id: UUID
    ratings: dict[str, int] = Field(min_length=1, max_length=10)
    recommendation: Literal["strong_hire", "hire", "no_hire", "strong_no_hire"]
    strengths: str | None = Field(default=None, max_length=2000)
    concerns: str | None = Field(default=None, max_length=2000)
    summary: str = Field(min_length=1, max_length=4000)

    @model_validator(mode="after")
    def _ratings_range(self) -> SubmitScorecardInput:
        if any(not 1 <= value <= 5 for value in self.ratings.values()):
            raise ValueError("ratings must be between 1 and 5")
        return self


class _HiringTool(AgentTool):
    two_phase = True

    def __init__(
        self,
        uow_factory: UnitOfWorkFactory,
        *,
        clock: Clock,
        calendars: CalendarProvider,
    ) -> None:
        self._uow_factory = uow_factory
        self._clock = clock
        self._calendars = calendars
        self._propose = ProposeInterviewSlots(uow_factory, clock=clock, calendars=calendars)
        self._create = CreateInterview(uow_factory, clock=clock, calendars=calendars)
        self._scorecard = SubmitScorecard(uow_factory, clock=clock)

    def _inner_key(self, context: ToolContext, tool: str) -> str:
        key = derived_idempotency_key(context, tool)
        assert key is not None
        return key

    def read(self, context: ToolContext, arguments: Any) -> ToolOutcome:
        raise ApplicationError("state_conflict", status=409)


class ScheduleInterviewTool(_HiringTool):
    """Two-phase interview scheduling with server-ranked slots."""

    name = "schedule_interview"
    version = "1.0"
    scope_groups = (frozenset({"hr"}),)
    rate_limit = (30, 60)

    def validate(self, arguments: Mapping[str, Any]) -> ScheduleInterviewInput:
        try:
            return ScheduleInterviewInput.model_validate(dict(arguments))
        except ValidationError as error:
            raise validation_error("schedule_interview arguments") from error

    def preview(self, context: ToolContext, arguments: ScheduleInterviewInput) -> ToolPreview:
        slots = tuple(
            ProposedSlot(
                start_at=item.start_at,
                end_at=item.end_at,
                timezone=item.timezone,
            )
            for item in arguments.proposed_slots
        )
        window = DateRange(
            starts_on=min(slot.start_at.date() for slot in slots),
            ends_on=max(slot.end_at.date() for slot in slots),
        )
        proposed = self._propose.execute(
            actor_user_id=context.principal.profile.user_id,
            interviewer_employee_ids=tuple(arguments.interviewer_employee_ids),
            window=window,
            duration_minutes=arguments.duration_minutes,
            request_id=context.request_id,
        )
        preview = {
            "candidate_id": str(arguments.candidate_id),
            "proposed_slots": list(proposed),
            "selected_slot_index": (
                arguments.selected_slot_index if arguments.selected_slot_index is not None else 0
            ),
            "conflicts": [],
            "interviewer_availability": [],
            "warnings": [] if len(proposed) >= 3 else [{"code": "fewer_than_three_slots"}],
        }
        return ToolPreview(
            preview=preview,
            preview_hash=preview_digest(preview=preview),
        )

    def execute(self, context: ToolContext, arguments: ScheduleInterviewInput) -> ToolOutcome:
        result = self._create.execute(
            actor_user_id=context.principal.profile.user_id,
            candidate_id=arguments.candidate_id,
            requisition_id=arguments.requisition_id,
            round_no=arguments.round,
            interviewer_employee_ids=tuple(arguments.interviewer_employee_ids),
            proposed_slots=tuple(
                ProposedSlot(
                    start_at=item.start_at,
                    end_at=item.end_at,
                    timezone=item.timezone,
                )
                for item in arguments.proposed_slots
            ),
            selected_slot_index=arguments.selected_slot_index,
            duration_minutes=arguments.duration_minutes,
            mode=InterviewMode(arguments.mode),
            idempotency_key=self._inner_key(context, self.name),
            request_hash=sha256_hex(arguments.model_dump(mode="json")),
            method="POST",
            path=f"/api/v1/agent/tools/{self.name}",
            request_id=context.request_id,
        )
        body = result.body
        return ToolOutcome(
            result={
                "interview_id": body["id"],
                "candidate_id": body["candidate_id"],
                "round": body["round"],
                "selected_slot_index": body["selected_slot_index"],
                "proposed_slots": body["proposed_slots"],
                "interviewer_employee_ids": body["interviewer_employee_ids"],
                "scheduled_at": body["scheduled_at"],
                "duration_minutes": body["duration_minutes"],
                "mode": body["mode"],
                "calendar_event_id": None,
                "notification_queued": True,
            },
            entity_type="interview",
            entity_id=UUID(str(body["id"])),
            replayed=result.replayed,
        )


class SubmitScorecardTool(_HiringTool):
    """Two-phase blind scorecard submission for the assigned interviewer."""

    name = "submit_scorecard"
    version = "1.0"
    scope_groups = (frozenset({"interviewer"}),)
    rate_limit = (30, 60)

    def validate(self, arguments: Mapping[str, Any]) -> SubmitScorecardInput:
        try:
            return SubmitScorecardInput.model_validate(dict(arguments))
        except ValidationError as error:
            raise validation_error("submit_scorecard arguments") from error

    def _context_view(
        self, context: ToolContext, arguments: SubmitScorecardInput
    ) -> dict[str, Any]:
        now = self._clock.now()
        with self._uow_factory() as uow:
            profile = uow.directory.load_profile(context.principal.profile.user_id, now=now)
            if profile is None or profile.employee_id is None:
                raise ApplicationError("forbidden", status=403)
            candidate = uow.candidates.get_by_interview(arguments.interview_id)
            if candidate is None or candidate.id != arguments.candidate_id:
                raise ApplicationError("not_found", status=404)
            interview = candidate.interview(arguments.interview_id)
            if profile.employee_id not in interview.interviewer_employee_ids:
                raise ApplicationError("forbidden", status=403)
            view = interview_context_view(
                candidate,
                interview,
                viewer_user_id=context.principal.profile.user_id,
            )
            view["first_name"] = candidate.first_name
            view["last_name"] = candidate.last_name
            view["candidate_status"] = candidate.status.value
            return view

    def preview(self, context: ToolContext, arguments: SubmitScorecardInput) -> ToolPreview:
        if arguments.interviewer_user_id != context.principal.profile.user_id:
            raise ApplicationError("forbidden", status=403)
        view = self._context_view(context, arguments)
        preview = {
            "interview_id": view["interview_id"],
            "interviewer_user_id": str(context.principal.profile.user_id),
            "interviewer_employee_id": str(context.principal.profile.employee_id),
            "candidate": {
                "candidate_id": view["candidate_id"],
                "first_name": view["first_name"],
                "last_name": view["last_name"],
                "status": view["candidate_status"],
            },
            "interview": {
                "interview_id": view["interview_id"],
                "requisition_id": view["requisition_id"],
                "round": view["round"],
                "scheduled_at": view["scheduled_at"],
                "duration_minutes": view["duration_minutes"],
                "mode": view["mode"],
            },
            "criteria": view["criteria"],
            "my_scorecard": view["my_scorecard"],
            "is_blind": True,
            "both_submitted": view["scorecards_submitted"] >= 2,
            "dissent_detected": False,
            "warnings": [],
        }
        return ToolPreview(
            preview=preview,
            preview_hash=preview_digest(preview=preview),
        )

    def execute(self, context: ToolContext, arguments: SubmitScorecardInput) -> ToolOutcome:
        if arguments.interviewer_user_id != context.principal.profile.user_id:
            raise ApplicationError("forbidden", status=403)
        result = self._scorecard.execute(
            actor_user_id=context.principal.profile.user_id,
            interview_id=arguments.interview_id,
            candidate_id=arguments.candidate_id,
            interviewer_user_id=arguments.interviewer_user_id,
            recommendation=Recommendation(arguments.recommendation),
            ratings=dict(arguments.ratings),
            summary=arguments.summary,
            strengths=arguments.strengths,
            concerns=arguments.concerns,
            idempotency_key=self._inner_key(context, self.name),
            request_hash=sha256_hex(arguments.model_dump(mode="json")),
            method="POST",
            path=f"/api/v1/agent/tools/{self.name}",
            request_id=context.request_id,
        )
        body = result.body
        return ToolOutcome(
            result={
                "scorecard_id": body["id"],
                "interview_id": body["interview_id"],
                "candidate_id": body["candidate_id"],
                "interviewer_user_id": body["interviewer_user_id"],
                "interviewer_employee_id": body["interviewer_employee_id"],
                "is_blind": body["is_blind"],
                "recommendation": body["recommendation"],
                "submitted_at": body["submitted_at"],
                "locked": True,
                "both_submitted": body["both_submitted"],
                "dissent_detected": body["dissent_detected"],
            },
            entity_type="scorecard",
            entity_id=UUID(str(body["id"])),
            replayed=result.replayed,
        )
