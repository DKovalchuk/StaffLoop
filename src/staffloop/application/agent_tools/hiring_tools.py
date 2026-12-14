"""Hiring agent tools: schedule_interview, submit_scorecard and make_offer.

The dry-run previews reuse the deterministic hiring use cases; the confirm calls the existing
transactional use cases. ``make_offer`` returns the immutable offer DOCX metadata.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date, datetime
from decimal import Decimal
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
from staffloop.application.documents.hiring import GenerateHiringDocument
from staffloop.application.hiring.common import token_hash
from staffloop.application.hiring.offers import AcceptOffer, CreateOffer
from staffloop.application.hiring.pipeline import (
    CreateInterview,
    ProposeInterviewSlots,
    SubmitScorecard,
)
from staffloop.application.hiring.views import document_meta_view, interview_context_view
from staffloop.application.ports.hiring import CalendarProvider
from staffloop.application.ports.identity import ApplicationError, UnitOfWorkFactory
from staffloop.core.clock import Clock
from staffloop.domain.hiring.candidate import InterviewMode, ProposedSlot, Recommendation
from staffloop.domain.shared.value_objects import DateRange
from staffloop.i18n.catalog import CatalogSet, Translator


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
    principal_binding = "agent"
    two_phase = True

    def __init__(
        self,
        uow_factory: UnitOfWorkFactory,
        *,
        clock: Clock,
        calendars: CalendarProvider,
        documents: GenerateHiringDocument | None = None,
        catalogs: CatalogSet | None = None,
    ) -> None:
        self._uow_factory = uow_factory
        self._clock = clock
        self._calendars = calendars
        self._catalogs = catalogs
        self._propose = ProposeInterviewSlots(uow_factory, clock=clock, calendars=calendars)
        self._create = CreateInterview(uow_factory, clock=clock, calendars=calendars)
        self._scorecard = SubmitScorecard(uow_factory, clock=clock)
        self._offers = CreateOffer(uow_factory, clock=clock, documents=documents)
        self._accept_offer = AcceptOffer(uow_factory, clock=clock, documents=documents)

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


class SalaryInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    amount: str = Field(pattern=r"^[0-9]+(\.[0-9]{1,2})?$")
    currency: Literal["MDL"]


class MakeOfferInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    candidate_id: UUID
    requisition_id: UUID
    position_id: UUID
    start_date: date
    salary: SalaryInput
    probation_months: int = Field(default=3, ge=0, le=6)
    work_schedule_id: UUID
    end_date: date | None = None
    expires_at: datetime
    locale: Literal["ru", "ro", "en"] = "ru"
    send: bool = True

    @model_validator(mode="after")
    def _tool_contract(self) -> MakeOfferInput:
        if not self.send:
            raise ValueError("send must be true for the make_offer agent tool")
        if self.expires_at.tzinfo is None:
            raise ValueError("expires_at must include a timezone")
        if self.end_date is not None and self.end_date <= self.start_date:
            raise ValueError("end_date must be after start_date")
        return self


class MakeOfferTool(_HiringTool):
    """Two-phase offer creation with the immutable offer DOCX metadata."""

    name = "make_offer"
    version = "1.0"
    scope_groups = (frozenset({"hr"}),)
    rate_limit = (20, 60)

    def validate(self, arguments: Mapping[str, Any]) -> MakeOfferInput:
        try:
            return MakeOfferInput.model_validate(dict(arguments))
        except ValidationError as error:
            raise validation_error("make_offer arguments") from error

    def preview(self, context: ToolContext, arguments: MakeOfferInput) -> ToolPreview:
        payload = self._offers.preview(
            actor_user_id=context.principal.profile.user_id,
            candidate_id=arguments.candidate_id,
            requisition_id=arguments.requisition_id,
            position_id=arguments.position_id,
            start_date=arguments.start_date,
            salary=Decimal(arguments.salary.amount),
            currency=arguments.salary.currency,
            probation_months=arguments.probation_months,
            work_schedule_id=arguments.work_schedule_id,
            end_date=arguments.end_date,
            expires_at=arguments.expires_at,
            locale=arguments.locale,
            request_id=context.request_id,
        )
        return ToolPreview(preview=payload, preview_hash=preview_digest(preview=payload))

    def execute(self, context: ToolContext, arguments: MakeOfferInput) -> ToolOutcome:
        result = self._offers.execute(
            actor_user_id=context.principal.profile.user_id,
            candidate_id=arguments.candidate_id,
            requisition_id=arguments.requisition_id,
            position_id=arguments.position_id,
            start_date=arguments.start_date,
            salary=Decimal(arguments.salary.amount),
            currency=arguments.salary.currency,
            probation_months=arguments.probation_months,
            work_schedule_id=arguments.work_schedule_id,
            end_date=arguments.end_date,
            expires_at=arguments.expires_at,
            send=True,
            locale=arguments.locale,
            idempotency_key=self._inner_key(context, self.name),
            request_hash=sha256_hex(arguments.model_dump(mode="json")),
            method="POST",
            path=f"/api/v1/agent/tools/{self.name}",
            request_id=context.request_id,
        )
        body = result.body
        document = body.get("document")
        if not isinstance(document, Mapping):
            # The create use case generates the DOCX after its first commit; an idempotent
            # replay may carry the pre-document body. Reload the immutable artifact here.
            with self._uow_factory() as uow:
                stored = uow.offers.get(UUID(str(body["id"])))
                if stored is not None and stored.document_id is not None:
                    stored_document = cast(Any, uow).documents.get(stored.document_id)
                    if stored_document is not None:
                        document = document_meta_view(stored_document)
                        body = {**body, "document": document}
        if not isinstance(document, Mapping):
            raise ApplicationError("not_eligible", status=422)
        return ToolOutcome(
            result={
                "offer_id": body["id"],
                "offer_no": body["offer_no"],
                "status": body["status"],
                "candidate_id": body["candidate_id"],
                "candidate_status": "offer_sent",
                "probation_end_date": body["probation_end_date"],
                "document": {
                    "id": document["id"],
                    "family": document["family"],
                    "locale": document["locale"],
                    "template_version": document["template_version"],
                    "sha256": document["sha256"],
                },
                "expires_at": body["expires_at"],
            },
            entity_type="offer",
            entity_id=UUID(str(body["id"])),
            audit_fields={"document_hash": document["sha256"]},
            replayed=result.replayed,
        )


class AcceptOfferInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    offer_token: str = Field(min_length=20, max_length=256)
    full_name: str = Field(min_length=2, max_length=200)
    consent: Literal[True]
    locale: Literal["ru", "ro", "en"] = "ru"


class AcceptOfferTool(_HiringTool):
    """Offer-token tool: preview and atomically accept the offer with its CIM."""

    principal_binding = "offer_token"
    name = "accept_offer"
    version = "1.0"
    scope_groups = (frozenset({"candidate_token"}),)
    rate_limit = (10, 60)

    def validate(self, arguments: Mapping[str, Any]) -> AcceptOfferInput:
        try:
            return AcceptOfferInput.model_validate(dict(arguments))
        except ValidationError as error:
            raise validation_error("accept_offer arguments") from error

    def _offer_hash(self, context: ToolContext, arguments: AcceptOfferInput) -> str:
        offer_hash = context.principal.offer_token_hash
        if offer_hash is None or token_hash(arguments.offer_token) != offer_hash:
            raise ApplicationError("offer_token_invalid", status=401)
        return offer_hash

    def preview(self, context: ToolContext, arguments: AcceptOfferInput) -> ToolPreview:
        offer_hash = self._offer_hash(context, arguments)
        payload = self._accept_offer.preview(
            offer_token_hash=offer_hash,
            full_name=arguments.full_name,
            consent=bool(arguments.consent),
        )
        assert self._catalogs is not None
        translator = Translator(self._catalogs, arguments.locale)
        payload["onboarding_task_titles"] = [
            translator.t(key) for key in payload["onboarding_task_titles"]
        ]
        return ToolPreview(preview=payload, preview_hash=preview_digest(preview=payload))

    def execute(self, context: ToolContext, arguments: AcceptOfferInput) -> ToolOutcome:
        offer_hash = self._offer_hash(context, arguments)
        result = self._accept_offer.execute(
            offer_token_hash=offer_hash,
            full_name=arguments.full_name,
            consent=bool(arguments.consent),
            locale=arguments.locale,
            idempotency_key=self._inner_key(context, self.name),
            request_hash=sha256_hex(arguments.model_dump(mode="json")),
            method="POST",
            path=f"/api/v1/agent/tools/{self.name}",
            request_id=context.request_id,
        )
        body = result.body
        documents = body.get("documents") or []
        if not any(document.get("family") == "cim" for document in documents):
            employee_id = UUID(str(body["employee"]["id"]))
            with self._uow_factory() as uow:
                stored_documents = cast(Any, uow).documents.list_for_employee(employee_id)
            documents = [
                document_meta_view(document)
                for document in stored_documents
                if document.family.value == "cim"
            ]
        if not any(document.get("family") == "cim" for document in documents):
            raise ApplicationError("not_eligible", status=422)
        return ToolOutcome(
            result={
                "offer_id": body["offer_id"],
                "offer_status": body["offer_status"],
                "candidate_id": body["candidate_id"],
                "candidate_status": body["candidate_status"],
                "employee_id": body["employee"]["id"],
                "contract_id": body["contract_id"],
                "onboarding_task_ids": [task["id"] for task in body["onboarding_tasks"]],
                "document_ids": [document["id"] for document in documents],
                "accepted_at": body["accepted_at"],
            },
            entity_type="offer",
            entity_id=UUID(str(body["offer_id"])),
            audit_fields={"document_ids": [document["id"] for document in documents]},
            replayed=result.replayed,
        )
