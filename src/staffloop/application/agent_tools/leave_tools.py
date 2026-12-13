"""Mutating leave/sick tools: propose_leave, report_sick and decide_request."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date
from typing import Any, Literal, cast
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from staffloop.application.absences.ports import PolicyCatalogue, RequestUnitOfWorkFactory
from staffloop.application.absences.workflow import (
    DecideRequest,
    RecordSickLeave,
    SubmitLeaveRequest,
)
from staffloop.application.agent_tools.canonical import preview_digest, sha256_hex
from staffloop.application.agent_tools.contracts import (
    AgentTool,
    ToolContext,
    ToolOutcome,
    ToolPreview,
    derived_idempotency_key,
    validation_error,
)
from staffloop.application.ports.identity import ApplicationError, UnitOfWorkFactory
from staffloop.core.clock import Clock
from staffloop.domain.absences.absence_type import AbsenceUnit

LeaveCode = Literal[
    "annual", "unpaid", "maternity", "parental_paid", "parental_unpaid", "time_off"
]


class ProposeLeaveInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    employee_id: UUID | None = None
    absence_type: LeaveCode
    start_date: date
    end_date: date
    unit: AbsenceUnit | None = None
    reason: str | None = Field(default=None, max_length=1000)
    supporting_document_ids: list[UUID] = Field(default_factory=list, max_length=10)
    locale: Literal["ru", "ro", "en"] | None = None

    @model_validator(mode="after")
    def _ordered(self) -> ProposeLeaveInput:
        if self.end_date < self.start_date:
            raise ValueError("end_date must not be before start_date")
        return self


class MedicalCertificateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    number: str = Field(min_length=1, max_length=64)
    issued_on: date
    issued_by: str | None = Field(default=None, max_length=200)
    document_id: UUID | None = None


class ReportSickInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    employee_id: UUID | None = None
    start_date: date
    end_date: date
    medical_certificate: MedicalCertificateInput
    note: str | None = Field(default=None, max_length=1000)
    locale: Literal["ru", "ro", "en"] | None = None

    @model_validator(mode="after")
    def _ordered(self) -> ReportSickInput:
        if self.end_date < self.start_date:
            raise ValueError("end_date must not be before start_date")
        return self


class DecideRequestInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    request_id: UUID
    decision: Literal["approve", "reject", "veto"]
    comment: str | None = Field(default=None, max_length=2000)
    alternative_id: str | None = None
    expected_version: int = Field(ge=0)
    delegation_id: UUID | None = None

    @model_validator(mode="after")
    def _comment(self) -> DecideRequestInput:
        if self.decision in {"reject", "veto"} and not (self.comment or "").strip():
            raise ValueError("comment is required for reject and veto")
        return self


class _LeaveTool(AgentTool):
    two_phase = True

    def __init__(
        self, uow_factory: UnitOfWorkFactory, *, clock: Clock, policies: PolicyCatalogue
    ) -> None:
        self._uow_factory = uow_factory
        self._clock = clock
        self._policies = policies
        request_factory = cast(RequestUnitOfWorkFactory, uow_factory)
        self._leave = SubmitLeaveRequest(request_factory, clock=clock, policies=policies)
        self._sick = RecordSickLeave(request_factory, clock=clock, policies=policies)
        self._decide = DecideRequest(request_factory, clock=clock, policies=policies)

    def read(self, context: ToolContext, arguments: Any) -> ToolOutcome:
        raise ApplicationError("state_conflict", status=409)

    def _self_employee(self, context: ToolContext, requested: UUID | None) -> None:
        if requested is not None and requested != context.principal.profile.employee_id:
            raise ApplicationError("forbidden", status=403)

    @staticmethod
    def _preview(
        payload: dict[str, object], *, warnings: tuple[str, ...] = ()
    ) -> ToolPreview:
        facts_hash = payload.pop("facts_hash", None)
        policy_version = payload.pop("policy_version", None)
        trace = payload.pop("trace", None)
        assert isinstance(facts_hash, str | type(None))
        assert isinstance(policy_version, int | type(None))
        # The trace id and the veto deadline are generated per evaluation; they are shown
        # in the preview but are not part of the stable binding hash.
        stable = dict(payload)
        evaluation = stable.get("evaluation")
        if isinstance(evaluation, Mapping):
            stable["evaluation"] = {
                key: value for key, value in evaluation.items() if key != "trace_id"
            }
        stable.pop("veto_deadline", None)
        digest = preview_digest(
            preview=stable,
            policy_version=policy_version,
            facts_hash=facts_hash,
        )
        return ToolPreview(
            preview=payload,
            preview_hash=digest,
            policy_version=policy_version,
            facts_hash=facts_hash,
            trace=trace if isinstance(trace, Mapping) else None,
            warnings=warnings,
        )


class ProposeLeaveTool(_LeaveTool):
    """Two-phase leave proposal with the deterministic preview and trace."""

    name = "propose_leave"
    version = "1.0"
    scope_groups = (frozenset({"employee"}),)
    rate_limit = (30, 60)

    def validate(self, arguments: Mapping[str, Any]) -> ProposeLeaveInput:
        try:
            return ProposeLeaveInput.model_validate(dict(arguments))
        except ValidationError as error:
            raise validation_error("propose_leave arguments") from error

    def preview(self, context: ToolContext, arguments: ProposeLeaveInput) -> ToolPreview:
        self._self_employee(context, arguments.employee_id)
        payload = self._leave.preview(
            actor_user_id=context.principal.profile.user_id,
            absence_type_code=arguments.absence_type,
            starts_on=arguments.start_date,
            ends_on=arguments.end_date,
            unit=arguments.unit.value if arguments.unit else None,
            supporting_document_ids=tuple(arguments.supporting_document_ids),
            request_id=context.request_id,
            request_id_header=(
                str(context.correlation_id) if context.correlation_id is not None else None
            ),
        )
        return self._preview(payload)

    def execute(self, context: ToolContext, arguments: ProposeLeaveInput) -> ToolOutcome:
        self._self_employee(context, arguments.employee_id)
        result = self._leave.execute(
            actor_user_id=context.principal.profile.user_id,
            absence_type_code=arguments.absence_type,
            starts_on=arguments.start_date,
            ends_on=arguments.end_date,
            unit=arguments.unit.value if arguments.unit else None,
            reason=arguments.reason,
            supporting_document_ids=tuple(arguments.supporting_document_ids),
            idempotency_key=derived_idempotency_key(context, self.name) or "",
            request_hash=sha256_hex(arguments.model_dump(mode="json")),
            method="POST",
            path=f"/api/v1/agent/tools/{self.name}",
            request_id_header=(
                str(context.correlation_id) if context.correlation_id is not None else None
            ),
            request_id=context.request_id,
        )
        request = result.body["request"]
        assert isinstance(request, Mapping)
        return ToolOutcome(
            result={
                "request_id": request["id"],
                "status": request["status"],
                "absence_id": request["absence_id"],
                "approval_ids": [],
                "decision_trace_id": request["decision_trace_id"],
                "next_actions": _next_actions(str(request["status"])),
                "created_at": request["created_at"],
            },
            entity_type="leave_request",
            entity_id=UUID(str(request["id"])),
            trace_id=str(request["decision_trace_id"]) if request["decision_trace_id"] else None,
            replayed=result.replayed,
        )


class ReportSickTool(_LeaveTool):
    """Two-phase sick record; no approval is created."""

    name = "report_sick"
    version = "1.0"
    scope_groups = (frozenset({"employee"}),)
    rate_limit = (30, 60)

    def validate(self, arguments: Mapping[str, Any]) -> ReportSickInput:
        try:
            return ReportSickInput.model_validate(dict(arguments))
        except ValidationError as error:
            raise validation_error("report_sick arguments") from error

    def preview(self, context: ToolContext, arguments: ReportSickInput) -> ToolPreview:
        self._self_employee(context, arguments.employee_id)
        payload = self._sick.preview(
            actor_user_id=context.principal.profile.user_id,
            starts_on=arguments.start_date,
            ends_on=arguments.end_date,
            certificate_number=arguments.medical_certificate.number,
            certificate_issued_on=arguments.medical_certificate.issued_on,
            certificate_document_id=arguments.medical_certificate.document_id,
            request_id=context.request_id,
            request_id_header=(
                str(context.correlation_id) if context.correlation_id is not None else None
            ),
        )
        return self._preview(payload)

    def execute(self, context: ToolContext, arguments: ReportSickInput) -> ToolOutcome:
        self._self_employee(context, arguments.employee_id)
        result = self._sick.execute(
            actor_user_id=context.principal.profile.user_id,
            starts_on=arguments.start_date,
            ends_on=arguments.end_date,
            certificate_number=arguments.medical_certificate.number,
            certificate_issued_on=arguments.medical_certificate.issued_on,
            certificate_document_id=arguments.medical_certificate.document_id,
            note=arguments.note,
            idempotency_key=derived_idempotency_key(context, self.name) or "",
            request_hash=sha256_hex(arguments.model_dump(mode="json")),
            method="POST",
            path=f"/api/v1/agent/tools/{self.name}",
            request_id_header=(
                str(context.correlation_id) if context.correlation_id is not None else None
            ),
            request_id=context.request_id,
        )
        body = result.body
        request = body["request"]
        absence = body["absence"]
        assert isinstance(request, Mapping) and isinstance(absence, Mapping)
        return ToolOutcome(
            result={
                "request_id": request["id"],
                "status": "recorded",
                "absence_id": absence["id"],
                "split": body["split"],
                "coverage_alert": body["coverage_alert"],
                "payroll_mapping": body["payroll_mapping"],
                "decision_trace_id": body["trace_id"],
                "recorded_at": request["updated_at"],
            },
            entity_type="sick_absence",
            entity_id=UUID(str(absence["id"])),
            trace_id=str(body["trace_id"]),
            replayed=result.replayed,
        )


class DecideRequestTool(_LeaveTool):
    """Two-phase approve/reject/veto with SoD and version checks."""

    name = "decide_request"
    version = "1.0"
    scope_groups = (frozenset({"manager"}), frozenset({"director"}))
    rate_limit = (60, 60)

    def validate(self, arguments: Mapping[str, Any]) -> DecideRequestInput:
        try:
            return DecideRequestInput.model_validate(dict(arguments))
        except ValidationError as error:
            raise validation_error("decide_request arguments") from error

    def preview(self, context: ToolContext, arguments: DecideRequestInput) -> ToolPreview:
        payload = self._decide.preview(
            actor_user_id=context.principal.profile.user_id,
            request_id=arguments.request_id,
            decision=arguments.decision,
            comment=arguments.comment,
            alternative_id=arguments.alternative_id,
            expected_version=arguments.expected_version,
            request_id_header=context.request_id,
        )
        trace_id = payload.pop("trace_id", None)
        digest = preview_digest(preview=payload)
        return ToolPreview(
            preview=payload,
            preview_hash=digest,
            trace={"trace_id": trace_id} if trace_id else None,
        )

    def execute(self, context: ToolContext, arguments: DecideRequestInput) -> ToolOutcome:
        result = self._decide.execute(
            actor_user_id=context.principal.profile.user_id,
            request_id=arguments.request_id,
            decision=arguments.decision,
            comment=arguments.comment,
            alternative_id=arguments.alternative_id,
            expected_version=arguments.expected_version,
            idempotency_key=derived_idempotency_key(context, self.name) or "",
            request_hash=sha256_hex(arguments.model_dump(mode="json")),
            method="POST",
            path=f"/api/v1/agent/tools/{self.name}",
            request_id_header=context.request_id,
            correlation_id=str(context.correlation_id) if context.correlation_id else None,
        )
        body = result.body
        request = body["request"]
        approval = body["approval"]
        absence = body["absence"]
        assert isinstance(request, Mapping) and isinstance(approval, Mapping)
        return ToolOutcome(
            result={
                "request_id": request["id"],
                "status": request["status"],
                "approval_id": approval["id"],
                "approval_status": approval["status"],
                "absence_id": absence["id"] if isinstance(absence, Mapping) else None,
                "decision_trace_id": body["trace_id"],
                "decided_at": approval["decided_at"] or request["updated_at"],
            },
            entity_type="approval",
            entity_id=UUID(str(approval["id"])),
            trace_id=str(body["trace_id"]) if body["trace_id"] else None,
            replayed=result.replayed,
        )


def _next_actions(status: str) -> list[str]:
    return {
        "auto_approved": ["wait_for_veto_window"],
        "pending_manager": ["manager_decision"],
        "pending_director": ["director_decision"],
        "needs_doc": ["upload_document"],
        "rejected": ["review_reasons"],
    }.get(status, [])

