"""Request workflow aggregate: leave, sick record, resignation request shell.

One aggregate owns the request and its approval steps. The aggregate validates every state
machine edge from ``SPEC/02_DOMAIN.yaml``, refuses terminal rewrites and records the canonical
``request.*`` / ``approval.*`` events. It performs no I/O and reads no clock: the application
supplies the instant, the actor and the resolved policy outcome.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from enum import StrEnum
from uuid import UUID

from staffloop.domain.absences.absence_type import AbsenceUnit
from staffloop.domain.policy.veto import start_guard
from staffloop.domain.shared.entity import AggregateRoot, Entity
from staffloop.domain.shared.errors import InvalidTransition, InvariantViolation
from staffloop.domain.shared.events import DomainEvent
from staffloop.domain.shared.ids import new_id


class RequestType(StrEnum):
    ABSENCE = "absence"
    RESIGNATION = "resignation"


class RequestStatus(StrEnum):
    DRAFT = "draft"
    SUBMITTED = "submitted"
    AUTO_APPROVED = "auto_approved"
    PENDING_MANAGER = "pending_manager"
    PENDING_DIRECTOR = "pending_director"
    NEEDS_DOC = "needs_doc"
    APPROVED = "approved"
    REJECTED = "rejected"
    CANCELLED = "cancelled"
    MATERIALIZED = "materialized"
    RECORDED = "recorded"
    CLOSED = "closed"
    VETOED = "vetoed"


class ApprovalStatus(StrEnum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    DELEGATED = "delegated"
    VETOED = "vetoed"


TERMINAL_REQUEST_STATUSES = frozenset(
    {
        RequestStatus.REJECTED,
        RequestStatus.CANCELLED,
        RequestStatus.VETOED,
        RequestStatus.CLOSED,
    }
)
OUTCOME_REQUEST_STATUSES = frozenset(
    {
        RequestStatus.AUTO_APPROVED,
        RequestStatus.PENDING_MANAGER,
        RequestStatus.PENDING_DIRECTOR,
        RequestStatus.NEEDS_DOC,
        RequestStatus.RECORDED,
        RequestStatus.REJECTED,
    }
)
PENDING_STATUSES = frozenset({RequestStatus.PENDING_MANAGER, RequestStatus.PENDING_DIRECTOR})
_DECIDED_APPROVAL_STATUSES = frozenset(
    {
        ApprovalStatus.APPROVED,
        ApprovalStatus.REJECTED,
        ApprovalStatus.DELEGATED,
        ApprovalStatus.VETOED,
    }
)


def _require_aware(value: datetime, code: str) -> None:
    if value.tzinfo is None or value.utcoffset() is None:
        raise InvariantViolation(code)


def _decimal(value: object, code: str) -> Decimal:
    if value is None:
        return Decimal("0")
    try:
        parsed = value if isinstance(value, Decimal) else Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise InvariantViolation(code) from exc
    if not parsed.is_finite() or parsed < 0:
        raise InvariantViolation(code)
    return parsed


@dataclass(eq=False, kw_only=True)
class Approval(Entity[UUID]):
    """One human decision step of a request (``approvals``)."""

    request_id: UUID
    step_no: int
    approver_user_id: UUID
    status: ApprovalStatus
    is_fallback: bool = False
    delegated_from_user_id: UUID | None = None
    decided_at: datetime | None = None
    comment: str | None = None
    created_at: datetime
    updated_at: datetime

    def __post_init__(self) -> None:
        if self.step_no < 1:
            raise InvariantViolation("approval.step.invalid")
        if not isinstance(self.status, ApprovalStatus):
            raise InvariantViolation("approval.status.invalid")
        if self.status in _DECIDED_APPROVAL_STATUSES and self.decided_at is None:
            raise InvariantViolation("approval.decided_at.required")
        if self.status is ApprovalStatus.PENDING and self.decided_at is not None:
            raise InvariantViolation("approval.pending.decided_at")
        if self.decided_at is not None:
            _require_aware(self.decided_at, "approval.decided_at.naive")

    @classmethod
    def create_pending(
        cls,
        *,
        approval_id: UUID,
        request_id: UUID,
        step_no: int,
        approver_user_id: UUID,
        now: datetime,
        delegated_from_user_id: UUID | None = None,
        is_fallback: bool = False,
    ) -> Approval:
        _require_aware(now, "approval.now.naive")
        return cls(
            id=approval_id,
            request_id=request_id,
            step_no=step_no,
            approver_user_id=approver_user_id,
            status=ApprovalStatus.PENDING,
            is_fallback=is_fallback,
            delegated_from_user_id=delegated_from_user_id,
            created_at=now,
            updated_at=now,
        )

    @property
    def is_pending(self) -> bool:
        return self.status is ApprovalStatus.PENDING

    def approve(self, *, now: datetime) -> None:
        self._require_pending(now, "approval.approve")
        self.status = ApprovalStatus.APPROVED
        self.decided_at = now
        self.updated_at = now
        self.version += 1

    def reject(self, *, now: datetime, comment: str) -> None:
        if not comment.strip():
            raise InvariantViolation("approval.reject.comment_required")
        self._require_pending(now, "approval.reject")
        self.status = ApprovalStatus.REJECTED
        self.comment = comment.strip()
        self.decided_at = now
        self.updated_at = now
        self.version += 1

    def delegate(self, *, now: datetime, delegated_from_user_id: UUID) -> None:
        self._require_pending(now, "approval.delegate")
        if delegated_from_user_id == self.approver_user_id:
            raise InvariantViolation("approval.delegation.self")
        self.status = ApprovalStatus.DELEGATED
        self.delegated_from_user_id = delegated_from_user_id
        self.decided_at = now
        self.updated_at = now
        self.version += 1

    def veto(self, *, now: datetime, comment: str | None = None) -> None:
        if self.status is ApprovalStatus.VETOED:
            return
        if self.status is not ApprovalStatus.APPROVED:
            raise InvalidTransition(
                "approval.status.to_veto",
                details={"status": self.status.value},
            )
        self.status = ApprovalStatus.VETOED
        if comment is not None:
            self.comment = comment
        self.updated_at = now
        self.version += 1

    def _require_pending(self, now: datetime, code: str) -> None:
        _require_aware(now, f"{code}.now_naive")
        if self.status in _DECIDED_APPROVAL_STATUSES:
            raise InvalidTransition(
                "approval.status.terminal", details={"status": self.status.value}
            )
        if self.status is not ApprovalStatus.PENDING:
            raise InvalidTransition(code, details={"status": self.status.value})

    @classmethod
    def reconstitute(cls, **values: object) -> Approval:
        return cls(**values)  # type: ignore[arg-type]


@dataclass(eq=False, kw_only=True)
class Request(AggregateRoot[UUID]):
    """Workflow aggregate for absences and resignations."""

    organization_id: UUID
    request_no: str
    request_type: RequestType
    subject_employee_id: UUID
    requested_by_user_id: UUID
    created_by_user_id: UUID
    org_unit_id: UUID
    status: RequestStatus
    created_at: datetime
    updated_at: datetime
    absence_type_id: UUID | None = None
    starts_on: date | None = None
    ends_on: date | None = None
    unit: AbsenceUnit | None = None
    days_count: Decimal | None = None
    hours_count: Decimal | None = None
    policy_id: UUID | None = None
    policy_version: int | None = None
    current_approver_user_id: UUID | None = None
    submitted_at: datetime | None = None
    decided_at: datetime | None = None
    materialized_at: datetime | None = None
    closed_at: datetime | None = None
    cancelled_at: datetime | None = None
    vetoed_at: datetime | None = None
    veto_until: datetime | None = None
    reason: str | None = None
    decision_note: str | None = None
    approvals: tuple[Approval, ...] = field(default_factory=tuple)

    def __post_init__(self) -> None:
        if not isinstance(self.request_type, RequestType):
            raise InvariantViolation("request.type.invalid")
        if not isinstance(self.status, RequestStatus):
            raise InvariantViolation("request.status.invalid")
        if not self.request_no.strip():
            raise InvariantViolation("request.request_no.invalid")
        if self.request_type is RequestType.ABSENCE:
            if self.absence_type_id is None or self.starts_on is None or self.ends_on is None:
                raise InvariantViolation("request.absence.fields_required")
            if self.ends_on < self.starts_on:
                raise InvariantViolation("request.period.invalid")
        if self.unit is not None and not isinstance(self.unit, AbsenceUnit):
            raise InvariantViolation("request.unit.invalid")
        self.days_count = self._charge(self.days_count, "days_count")
        self.hours_count = self._charge(self.hours_count, "hours_count")
        if self.request_type is RequestType.ABSENCE and self.days_count + self.hours_count <= 0:
            raise InvariantViolation("request.charge.invalid")
        if (self.policy_id is None) != (self.policy_version is None):
            raise InvariantViolation("request.policy.pair_required")
        if self.policy_version is not None and self.policy_version < 1:
            raise InvariantViolation("request.policy_version.invalid")
        for instant, field_name in (
            (self.submitted_at, "submitted_at"),
            (self.decided_at, "decided_at"),
            (self.materialized_at, "materialized_at"),
            (self.closed_at, "closed_at"),
            (self.cancelled_at, "cancelled_at"),
            (self.vetoed_at, "vetoed_at"),
            (self.veto_until, "veto_until"),
            (self.created_at, "created_at"),
            (self.updated_at, "updated_at"),
        ):
            if instant is not None:
                _require_aware(instant, f"request.{field_name}.naive")
        steps: set[int] = set()
        for approval in self.approvals:
            if approval.request_id != self.id:
                raise InvariantViolation("request.approval.request_mismatch")
            if approval.step_no in steps:
                raise InvariantViolation("request.approval.step_duplicate")
            steps.add(approval.step_no)

    @staticmethod
    def _charge(value: object, field_name: str) -> Decimal:
        parsed = _decimal(value, f"request.{field_name}.invalid")
        return parsed

    @classmethod
    def submit_leave(
        cls,
        *,
        request_id: UUID,
        organization_id: UUID,
        request_no: str,
        subject_employee_id: UUID,
        requested_by_user_id: UUID,
        created_by_user_id: UUID,
        org_unit_id: UUID,
        starts_on: date,
        ends_on: date,
        unit: AbsenceUnit,
        days_count: object,
        now: datetime,
        absence_type_id: UUID | None = None,
        hours_count: object = Decimal("0"),
        reason: str | None = None,
        request_type: RequestType = RequestType.ABSENCE,
    ) -> Request:
        """Create a submitted absence request and record ``request.submitted``."""
        _require_aware(now, "request.now.naive")
        request = cls(
            id=request_id,
            organization_id=organization_id,
            request_no=request_no,
            request_type=request_type,
            subject_employee_id=subject_employee_id,
            requested_by_user_id=requested_by_user_id,
            created_by_user_id=created_by_user_id,
            org_unit_id=org_unit_id,
            status=RequestStatus.SUBMITTED,
            absence_type_id=absence_type_id,
            starts_on=starts_on,
            ends_on=ends_on,
            unit=unit,
            days_count=cls._charge(days_count, "days_count"),
            hours_count=cls._charge(hours_count, "hours_count"),
            reason=reason,
            submitted_at=now,
            created_at=now,
            updated_at=now,
        )
        request._record(
            "request.submitted",
            now,
            actor_id=requested_by_user_id,
            actor_type="user",
            request_type=request.request_type.value,
            absence_type_id=str(absence_type_id) if absence_type_id else None,
            starts_on=starts_on.isoformat() if starts_on else None,
            ends_on=ends_on.isoformat() if ends_on else None,
            unit=unit.value,
            days_count=str(request.days_count),
            hours_count=str(request.hours_count),
        )
        return request

    @classmethod
    def submit_resignation(
        cls,
        *,
        request_id: UUID,
        organization_id: UUID,
        request_no: str,
        subject_employee_id: UUID,
        requested_by_user_id: UUID,
        created_by_user_id: UUID,
        org_unit_id: UUID,
        now: datetime,
        reason: str | None = None,
    ) -> Request:
        """Create the resignation inbox row; notice/last day live on the offboarding case."""
        _require_aware(now, "request.now.naive")
        request = cls(
            id=request_id,
            organization_id=organization_id,
            request_no=request_no,
            request_type=RequestType.RESIGNATION,
            subject_employee_id=subject_employee_id,
            requested_by_user_id=requested_by_user_id,
            created_by_user_id=created_by_user_id,
            org_unit_id=org_unit_id,
            status=RequestStatus.SUBMITTED,
            reason=reason,
            submitted_at=now,
            created_at=now,
            updated_at=now,
        )
        request._record(
            "request.submitted",
            now,
            actor_id=requested_by_user_id,
            actor_type="user",
            request_type=RequestType.RESIGNATION.value,
        )
        return request

    def apply_outcome(
        self,
        status: RequestStatus,
        *,
        policy_id: UUID,
        policy_version: int,
        now: datetime,
        approver_user_id: UUID | None = None,
        approval_id: UUID | None = None,
        delegated_from_user_id: UUID | None = None,
        is_fallback: bool = False,
        veto_until: datetime | None = None,
    ) -> None:
        """Record the policy outcome on a submitted request.

        The application maps the ``DecisionTrace`` status here; the aggregate rejects any
        status that is not a declared outcome or any second evaluation of one request.
        """
        _require_aware(now, "request.now.naive")
        if self.status is RequestStatus.SUBMITTED:
            pass
        elif self.status in TERMINAL_REQUEST_STATUSES:
            raise InvalidTransition("request.terminal", details={"status": self.status.value})
        else:
            raise InvalidTransition(
                "request.outcome.invalid_source", details={"status": self.status.value}
            )
        if status not in OUTCOME_REQUEST_STATUSES:
            raise InvariantViolation(
                "request.outcome.invalid_status", details={"status": status.value}
            )
        if self.policy_id is not None:
            raise InvariantViolation("request.policy.already_pinned")
        if approver_user_id == self.requested_by_user_id:
            raise InvariantViolation("request.approval.self")
        if status in PENDING_STATUSES and approver_user_id is None:
            raise InvariantViolation("request.approver.required")
        if status in PENDING_STATUSES and approval_id is None:
            approval_id = new_id()
        if status is RequestStatus.AUTO_APPROVED:
            if veto_until is None:
                raise InvariantViolation("request.veto_until.required")
            _require_aware(veto_until, "request.veto_until.naive")

        self.policy_id = policy_id
        self.policy_version = policy_version
        self.current_approver_user_id = (
            approver_user_id
            if status in PENDING_STATUSES
            else (approver_user_id if status is RequestStatus.AUTO_APPROVED else None)
        )
        if status in {RequestStatus.AUTO_APPROVED, RequestStatus.RECORDED, RequestStatus.REJECTED}:
            self.decided_at = now
        if status is RequestStatus.AUTO_APPROVED:
            self.veto_until = veto_until
        if status in PENDING_STATUSES:
            assert approver_user_id is not None and approval_id is not None
            self.approvals = (
                Approval.create_pending(
                    approval_id=approval_id,
                    request_id=self.id,
                    step_no=1,
                    approver_user_id=approver_user_id,
                    delegated_from_user_id=delegated_from_user_id,
                    is_fallback=is_fallback,
                    now=now,
                ),
            )
        self.status = status

        if status is RequestStatus.AUTO_APPROVED:
            self._record(
                "request.auto_approved",
                now,
                status=status.value,
                policy_id=str(policy_id),
                policy_version=policy_version,
                veto_until=veto_until.isoformat() if veto_until else None,
            )
        elif status in PENDING_STATUSES:
            self._record(
                "request.routed",
                now,
                status=status.value,
                policy_id=str(policy_id),
                policy_version=policy_version,
                approver_user_id=str(approver_user_id),
                is_fallback=is_fallback,
                delegated_from_user_id=(
                    str(delegated_from_user_id) if delegated_from_user_id else None
                ),
            )
            self._record(
                "approval.requested",
                now,
                approval_id=str(approval_id),
                approver_user_id=str(approver_user_id),
                step_no=1,
            )
        elif status is RequestStatus.NEEDS_DOC:
            self._record(
                "request.needs_doc",
                now,
                status=status.value,
                policy_id=str(policy_id),
                policy_version=policy_version,
            )
        elif status is RequestStatus.REJECTED:
            self._record(
                "request.rejected",
                now,
                status=status.value,
                policy_id=str(policy_id),
                policy_version=policy_version,
            )
        else:
            self._touch(now)

    def approve(
        self,
        *,
        now: datetime,
        approver_user_id: UUID,
        comment: str | None = None,
        alternative_id: str | None = None,
        alternative_rank: int | None = None,
    ) -> None:
        self._require_decision_source(now, approver_user_id)
        approval = self._current_approval(approver_user_id)
        approval.approve(now=now)
        self.status = RequestStatus.APPROVED
        self.decided_at = now
        self.decision_note = comment
        self._record(
            "request.approved",
            now,
            actor_id=approver_user_id,
            actor_type="user",
            approved_by=str(approver_user_id),
            comment=comment,
            alternative_id=alternative_id,
            alternative_rank=alternative_rank,
        )
        self._record(
            "approval.approved",
            now,
            actor_id=approver_user_id,
            actor_type="user",
            approval_id=str(approval.id),
            step_no=approval.step_no,
            comment=comment,
        )

    def reject(self, *, now: datetime, approver_user_id: UUID, comment: str) -> None:
        if not comment.strip():
            raise InvariantViolation("request.reject.comment_required")
        self._require_decision_source(now, approver_user_id)
        approval = self._current_approval(approver_user_id)
        approval.reject(now=now, comment=comment)
        self.status = RequestStatus.REJECTED
        self.decided_at = now
        self.decision_note = comment.strip()
        self._record(
            "request.rejected",
            now,
            actor_id=approver_user_id,
            actor_type="user",
            rejected_by=str(approver_user_id),
            comment=comment.strip(),
        )
        self._record(
            "approval.rejected",
            now,
            actor_id=approver_user_id,
            actor_type="user",
            approval_id=str(approval.id),
            step_no=approval.step_no,
            comment=comment.strip(),
        )

    def veto(self, *, now: datetime, actor_user_id: UUID, reason: str) -> None:
        _require_aware(now, "request.now.naive")
        if self.status in TERMINAL_REQUEST_STATUSES:
            raise InvalidTransition("request.terminal", details={"status": self.status.value})
        if self.status not in {
            RequestStatus.AUTO_APPROVED,
            RequestStatus.APPROVED,
            RequestStatus.MATERIALIZED,
        }:
            raise InvalidTransition(
                "request.veto.not_eligible", details={"status": self.status.value}
            )
        if actor_user_id == self.requested_by_user_id:
            raise InvalidTransition("request.veto.self")
        if not reason.strip():
            raise InvariantViolation("request.veto.reason_required")
        if self.veto_until is None:
            raise InvalidTransition("request.veto.no_window")
        if self.starts_on is not None and now >= start_guard(self.starts_on):
            raise InvalidTransition("request.veto.after_start")
        if now >= self.veto_until:
            raise InvalidTransition(
                "request.veto.window_closed",
                details={"veto_until": self.veto_until.isoformat()},
            )
        for approval in self.approvals:
            if approval.status is ApprovalStatus.APPROVED:
                approval.veto(now=now, comment=reason.strip())
                self._record(
                    "approval.vetoed",
                    now,
                    actor_id=actor_user_id,
                    actor_type="user",
                    approval_id=str(approval.id),
                    step_no=approval.step_no,
                    comment=reason.strip(),
                )
        self.status = RequestStatus.VETOED
        self.vetoed_at = now
        self.decision_note = reason.strip()
        self._record(
            "request.vetoed",
            now,
            actor_id=actor_user_id,
            actor_type="user",
            vetoed_by=str(actor_user_id),
            reason=reason.strip(),
        )

    def attach_document(self, *, now: datetime) -> None:
        """Resume a needs-doc request after the required document was attached."""
        _require_aware(now, "request.now.naive")
        self._require(self.status is RequestStatus.NEEDS_DOC, "request.attach_document")
        self.status = RequestStatus.SUBMITTED
        self._record("request.submitted", now, documents_attached=True)

    def escalate(
        self,
        *,
        now: datetime,
        approver_user_id: UUID,
        approval_id: UUID,
        delegated_from_user_id: UUID | None = None,
    ) -> None:
        """Escalate a pending manager decision to the next approver (step 2)."""
        _require_aware(now, "request.now.naive")
        if self.status is not RequestStatus.PENDING_MANAGER:
            raise InvalidTransition(
                "request.escalate.invalid_source", details={"status": self.status.value}
            )
        if approver_user_id == self.requested_by_user_id:
            raise InvariantViolation("request.approval.self")
        if self.approvals:
            first = self.approvals[0]
            if first.status is ApprovalStatus.PENDING:
                first.status = ApprovalStatus.DELEGATED
                first.decided_at = now
                first.updated_at = now
                first.version += 1
        self.approvals = (
            *self.approvals,
            Approval.create_pending(
                approval_id=approval_id,
                request_id=self.id,
                step_no=len(self.approvals) + 1,
                approver_user_id=approver_user_id,
                delegated_from_user_id=delegated_from_user_id,
                now=now,
            ),
        )
        self.status = RequestStatus.PENDING_DIRECTOR
        self.current_approver_user_id = approver_user_id
        self._record(
            "request.routed",
            now,
            status=self.status.value,
            approver_user_id=str(approver_user_id),
            step_no=len(self.approvals),
            escalated=True,
        )

    def delegate_approval(
        self,
        *,
        now: datetime,
        approver_user_id: UUID,
        approval_id: UUID,
        delegated_from_user_id: UUID,
    ) -> None:
        """Replace the current pending approver with a delegate (same status)."""
        _require_aware(now, "request.now.naive")
        if self.status not in PENDING_STATUSES:
            raise InvalidTransition(
                "request.delegate.invalid_source", details={"status": self.status.value}
            )
        if approver_user_id == self.requested_by_user_id:
            raise InvalidTransition("request.approval.self")
        for approval in self.approvals:
            if approval.status is ApprovalStatus.PENDING:
                approval.status = ApprovalStatus.DELEGATED
                approval.decided_at = now
                approval.updated_at = now
                approval.version += 1
        self.approvals = (
            *self.approvals,
            Approval.create_pending(
                approval_id=approval_id,
                request_id=self.id,
                step_no=len(self.approvals) + 1,
                approver_user_id=approver_user_id,
                delegated_from_user_id=delegated_from_user_id,
                now=now,
            ),
        )
        self.current_approver_user_id = approver_user_id
        self._record(
            "approval.requested",
            now,
            approval_id=str(approval_id),
            approver_user_id=str(approver_user_id),
            step_no=len(self.approvals),
            delegated=True,
        )

    @staticmethod
    def _require(condition: bool, code: str) -> None:
        if not condition:
            raise InvalidTransition(code, details={})

    def record_materialization(self, *, now: datetime) -> None:
        """Attach the absence instant; ``approved`` becomes ``materialized``.

        Auto-approved and recorded requests keep their status because the veto window and the
        sick-record semantics are keyed on ``auto_approved`` and ``recorded``.
        """
        _require_aware(now, "request.now.naive")
        if self.materialized_at is not None:
            return
        if self.status not in {
            RequestStatus.AUTO_APPROVED,
            RequestStatus.APPROVED,
            RequestStatus.RECORDED,
        }:
            raise InvalidTransition(
                "request.materialize.invalid_source", details={"status": self.status.value}
            )
        self.materialized_at = now
        if self.status is RequestStatus.APPROVED:
            self.status = RequestStatus.MATERIALIZED
        self._record("request.materialized", now, status=self.status.value)

    def close(self, *, now: datetime) -> None:
        _require_aware(now, "request.now.naive")
        if self.status is RequestStatus.CLOSED:
            return
        if self.status in TERMINAL_REQUEST_STATUSES:
            raise InvalidTransition("request.terminal", details={"status": self.status.value})
        if self.status not in {RequestStatus.MATERIALIZED, RequestStatus.RECORDED}:
            raise InvalidTransition(
                "request.close.invalid_source", details={"status": self.status.value}
            )
        self.status = RequestStatus.CLOSED
        self.closed_at = now
        self._record("request.closed", now, status=self.status.value)

    def cancel(self, *, now: datetime, reason: str | None = None) -> None:
        _require_aware(now, "request.now.naive")
        if self.status in TERMINAL_REQUEST_STATUSES:
            raise InvalidTransition("request.terminal", details={"status": self.status.value})
        if self.status not in {
            RequestStatus.SUBMITTED,
            RequestStatus.PENDING_MANAGER,
            RequestStatus.PENDING_DIRECTOR,
            RequestStatus.NEEDS_DOC,
            RequestStatus.AUTO_APPROVED,
            RequestStatus.APPROVED,
            RequestStatus.MATERIALIZED,
        }:
            raise InvalidTransition(
                "request.cancel.invalid_source", details={"status": self.status.value}
            )
        self.status = RequestStatus.CANCELLED
        self.cancelled_at = now
        self.decision_note = reason
        self._record("request.cancelled", now, reason=reason)

    def _require_decision_source(self, now: datetime, approver_user_id: UUID) -> None:
        _require_aware(now, "request.now.naive")
        if approver_user_id == self.requested_by_user_id:
            raise InvalidTransition("request.approval.self")
        if self.status in TERMINAL_REQUEST_STATUSES:
            raise InvalidTransition("request.terminal", details={"status": self.status.value})
        if self.status not in PENDING_STATUSES:
            raise InvalidTransition(
                "request.approval.status", details={"status": self.status.value}
            )

    def _current_approval(self, approver_user_id: UUID) -> Approval:
        for approval in self.approvals:
            if approval.status is ApprovalStatus.PENDING:
                if approval.approver_user_id != approver_user_id:
                    raise InvalidTransition(
                        "request.approval.not_current",
                        details={
                            "expected": str(approval.approver_user_id),
                            "actual": str(approver_user_id),
                        },
                    )
                return approval
        raise InvalidTransition("request.approval.missing")

    def _touch(self, now: datetime) -> None:
        self.updated_at = now
        self.version += 1

    def _record(
        self,
        event_type: str,
        now: datetime,
        *,
        actor_id: UUID | None = None,
        actor_type: str = "system",
        **payload: object,
    ) -> None:
        _require_aware(now, "request.now.naive")
        self._touch(now)
        self.record(
            DomainEvent(
                event_id=new_id(),
                event_type=event_type,
                event_version=1,
                occurred_at=now,
                aggregate_type="request",
                aggregate_id=self.id,
                aggregate_version=self.version,
                actor_id=actor_id,
                actor_type=actor_type,
                payload=dict(payload),
            )
        )

    @classmethod
    def reconstitute(cls, **values: object) -> Request:
        """Rebuild from persistence without emitting events."""
        return cls(**values)  # type: ignore[arg-type]
