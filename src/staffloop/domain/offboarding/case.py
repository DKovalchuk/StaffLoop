"""Offboarding case aggregate (SPEC/02 OffboardingCase, AC-05).

The aggregate owns notice/last-day facts, the checklist, settlement, date-X termination and
archive. Access revocation, agent-token revocation and pending-request cancellation are
orchestrated by the application layer because they cross aggregates; the case only records
the state transition and the audited decision.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from staffloop.domain.offboarding.compensation import ZERO, LeaveBucket, unused_leave_days
from staffloop.domain.offboarding.enums import (
    OffboardingReason,
    OffboardingStatus,
    OffboardingTaskStatus,
    TaskType,
)
from staffloop.domain.offboarding.notice import NoticeResult, WithdrawalClosed
from staffloop.domain.offboarding.tasks import OffboardingTask
from staffloop.domain.shared.entity import AggregateRoot
from staffloop.domain.shared.errors import InvalidTransition, InvariantViolation
from staffloop.domain.shared.events import DomainEvent
from staffloop.domain.shared.ids import new_id

_RESIGNATION_REASONS = frozenset(
    {
        OffboardingReason.RESIGNATION,
        OffboardingReason.MUTUAL_AGREEMENT,
        OffboardingReason.FIXED_TERM_END,
    }
)
_IMMEDIATE_REASONS = frozenset({OffboardingReason.PROBATION_FAIL, OffboardingReason.DISMISSAL})


def _require_aware(value: datetime, code: str) -> None:
    if value.tzinfo is None or value.utcoffset() is None:
        raise InvariantViolation(code)


@dataclass(eq=False, kw_only=True)
class OffboardingCase(AggregateRoot[UUID]):
    """Resignation/termination case; aggregates its checklist and settlement."""

    organization_id: UUID
    employee_id: UUID
    case_no: str
    reason: OffboardingReason
    initiated_at: datetime
    initiated_by_user_id: UUID
    created_at: datetime
    updated_at: datetime
    status: OffboardingStatus = OffboardingStatus.INITIATED
    notice_start_date: date | None = None
    last_working_day: date | None = None
    termination_date: date | None = None
    notice_days: int | None = None
    notice_basis: str | None = None
    resignation_received_on: date | None = None
    withdrawal_deadline: date | None = None
    withdrawal_received_on: date | None = None
    unused_leave_days: Decimal = ZERO
    compensation_amount: Decimal | None = None
    currency: str = "MDL"
    settled_at: datetime | None = None
    terminated_at: datetime | None = None
    archived_at: datetime | None = None
    cancelled_at: datetime | None = None
    approved_by_user_id: UUID | None = None
    tasks: tuple[OffboardingTask, ...] = field(default_factory=tuple)

    def __post_init__(self) -> None:
        if not isinstance(self.reason, OffboardingReason):
            raise InvariantViolation("offboarding.reason.invalid")
        if not isinstance(self.status, OffboardingStatus):
            raise InvariantViolation("offboarding.status.invalid")
        if not self.case_no.strip():
            raise InvariantViolation("offboarding.case_no.empty")
        if not isinstance(self.unused_leave_days, Decimal):
            object.__setattr__(self, "unused_leave_days", Decimal(str(self.unused_leave_days)))
        if self.unused_leave_days < ZERO:
            raise InvariantViolation("offboarding.unused_leave_days.negative")
        if not isinstance(self.currency, str) or len(self.currency) != 3:
            raise InvariantViolation("offboarding.currency.invalid")
        _require_aware(self.initiated_at, "offboarding.initiated_at.naive")
        _require_aware(self.created_at, "offboarding.created_at.naive")
        _require_aware(self.updated_at, "offboarding.updated_at.naive")
        for instant, field_name in (
            (self.settled_at, "settled_at"),
            (self.terminated_at, "terminated_at"),
            (self.archived_at, "archived_at"),
            (self.cancelled_at, "cancelled_at"),
        ):
            if instant is not None:
                _require_aware(instant, f"offboarding.{field_name}.naive")
        if (
            self.last_working_day is not None
            and self.notice_start_date is not None
            and self.last_working_day < self.notice_start_date
        ):
            raise InvariantViolation("offboarding.last_working_day.before_notice_start")
        if self.reason is OffboardingReason.RESIGNATION and (
            self.resignation_received_on is None or self.withdrawal_deadline is None
        ):
            raise InvariantViolation("offboarding.resignation.fields_required")
        if self.reason in _IMMEDIATE_REASONS and self.notice_days not in {None, 0}:
            raise InvariantViolation("offboarding.probation_fail.notice_forbidden")
        if self.status is OffboardingStatus.ARCHIVED and self.archived_at is None:
            raise InvariantViolation("offboarding.archived_at.required")
        if self.status is OffboardingStatus.CANCELLED and (
            self.cancelled_at is None or self.withdrawal_received_on is None
        ):
            raise InvariantViolation("offboarding.cancelled_fields.required")
        if self.status is OffboardingStatus.SETTLED and self.settled_at is None:
            raise InvariantViolation("offboarding.settled_at.required")
        if self.status is OffboardingStatus.TERMINATED:
            if self.terminated_at is None:
                raise InvariantViolation("offboarding.terminated_at.required")
            if self.reason in _RESIGNATION_REASONS and self.settled_at is None:
                raise InvariantViolation("offboarding.settled_at.required")
        seen_sequences: set[int] = set()
        for task in self.tasks:
            if not isinstance(task, OffboardingTask):
                raise InvariantViolation("offboarding.task.invalid")
            if task.offboarding_case_id != self.id:
                raise InvariantViolation("offboarding.task.case_mismatch")
            if task.sequence in seen_sequences:
                raise InvariantViolation("offboarding.task.sequence_duplicate")
            seen_sequences.add(task.sequence)

    @classmethod
    def initiate_resignation(
        cls,
        *,
        case_id: UUID,
        organization_id: UUID,
        employee_id: UUID,
        case_no: str,
        submitted_on: date,
        notice: NoticeResult,
        unused_leave_days: Decimal,
        currency: str,
        initiated_by_user_id: UUID,
        now: datetime,
        tasks: Sequence[OffboardingTask],
    ) -> OffboardingCase:
        """Open a resignation case and start the notice period (status notice_running)."""
        if notice.withdrawal_deadline is None:
            raise InvariantViolation("offboarding.resignation.withdrawal_deadline_required")
        if notice.last_working_day < submitted_on:
            raise InvariantViolation("offboarding.last_working_day.before_submission")
        case = cls(
            id=case_id,
            organization_id=organization_id,
            employee_id=employee_id,
            case_no=case_no,
            reason=OffboardingReason.RESIGNATION,
            status=OffboardingStatus.INITIATED,
            initiated_at=now,
            initiated_by_user_id=initiated_by_user_id,
            created_at=now,
            updated_at=now,
            notice_start_date=notice.notice_start,
            last_working_day=notice.last_working_day,
            termination_date=notice.last_working_day,
            notice_days=notice.notice_days,
            notice_basis=f"{notice.rule_code}: {notice.legal_basis}",
            resignation_received_on=submitted_on,
            withdrawal_deadline=notice.withdrawal_deadline,
            unused_leave_days=unused_leave_days,
            currency=currency,
            tasks=tuple(tasks),
        )
        case._record_event(
            "offboarding.initiated",
            now,
            reason=case.reason.value,
            last_working_day=notice.last_working_day.isoformat(),
        )
        case.start_notice(now=now)
        return case

    @classmethod
    def initiate_without_notice(
        cls,
        *,
        case_id: UUID,
        organization_id: UUID,
        employee_id: UUID,
        case_no: str,
        reason: OffboardingReason,
        on: date,
        unused_leave_days: Decimal,
        currency: str,
        initiated_by_user_id: UUID,
        now: datetime,
        tasks: Sequence[OffboardingTask],
    ) -> OffboardingCase:
        """Probation failure/dismissal: the case starts and terminates immediately."""
        if reason not in _IMMEDIATE_REASONS:
            raise InvariantViolation("offboarding.immediate_reason.invalid")
        case = cls(
            id=case_id,
            organization_id=organization_id,
            employee_id=employee_id,
            case_no=case_no,
            reason=reason,
            status=OffboardingStatus.INITIATED,
            initiated_at=now,
            initiated_by_user_id=initiated_by_user_id,
            created_at=now,
            updated_at=now,
            notice_days=0,
            last_working_day=on,
            termination_date=on,
            unused_leave_days=unused_leave_days,
            currency=currency,
            tasks=tuple(tasks),
        )
        case._record_event(
            "offboarding.initiated", now, reason=reason.value, order_date=on.isoformat()
        )
        case.terminate_without_notice(now=now, on=on)
        return case

    @classmethod
    def initiate_by_agreement(
        cls,
        *,
        case_id: UUID,
        organization_id: UUID,
        employee_id: UUID,
        case_no: str,
        reason: OffboardingReason,
        last_working_day: date,
        unused_leave_days: Decimal,
        currency: str,
        initiated_by_user_id: UUID,
        now: datetime,
        tasks: Sequence[OffboardingTask],
    ) -> OffboardingCase:
        """Mutual agreement or fixed-term end: no statutory notice, agreed last day."""
        if reason not in {OffboardingReason.MUTUAL_AGREEMENT, OffboardingReason.FIXED_TERM_END}:
            raise InvariantViolation("offboarding.agreement_reason.invalid")
        notice_start = now.date() if now.date() <= last_working_day else last_working_day
        case = cls(
            id=case_id,
            organization_id=organization_id,
            employee_id=employee_id,
            case_no=case_no,
            reason=reason,
            status=OffboardingStatus.INITIATED,
            initiated_at=now,
            initiated_by_user_id=initiated_by_user_id,
            created_at=now,
            updated_at=now,
            notice_start_date=notice_start,
            last_working_day=last_working_day,
            termination_date=last_working_day,
            notice_days=0,
            notice_basis="mutual agreement or contract end; no statutory notice asserted",
            unused_leave_days=unused_leave_days,
            currency=currency,
            tasks=tuple(tasks),
        )
        case._record_event(
            "offboarding.initiated",
            now,
            reason=reason.value,
            last_working_day=last_working_day.isoformat(),
        )
        case.start_notice(now=now)
        return case

    def start_notice(self, *, now: datetime) -> None:
        self._require_status(OffboardingStatus.INITIATED, "offboarding.start_notice")
        if self.notice_start_date is None or self.last_working_day is None:
            raise InvariantViolation("offboarding.notice.fields_required")
        self.status = OffboardingStatus.NOTICE_RUNNING
        self._record_event(
            "offboarding.notice_started",
            now,
            notice_start=self.notice_start_date.isoformat(),
            last_working_day=self.last_working_day.isoformat(),
        )

    def start_handover(self, *, now: datetime) -> None:
        self._require_status(OffboardingStatus.NOTICE_RUNNING, "offboarding.start_handover")
        self.status = OffboardingStatus.HANDOVER
        self._record_event("offboarding.handover_started", now)

    def settle(
        self,
        *,
        now: datetime,
        unused_leave_days: Decimal | None = None,
        compensation_amount: Decimal | None = None,
        currency: str | None = None,
    ) -> None:
        self._require_status(OffboardingStatus.HANDOVER, "offboarding.settle")
        if unused_leave_days is not None:
            if unused_leave_days < ZERO:
                raise InvariantViolation("offboarding.unused_leave_days.negative")
            self.unused_leave_days = unused_leave_days
        if compensation_amount is not None and compensation_amount < ZERO:
            raise InvariantViolation("offboarding.compensation_amount.negative")
        self.compensation_amount = compensation_amount
        if currency is not None:
            self.currency = currency
        self.settled_at = now
        self.status = OffboardingStatus.SETTLED
        self._record_event(
            "offboarding.settled",
            now,
            unused_leave_days=str(self.unused_leave_days),
            compensation_amount=(
                str(self.compensation_amount) if self.compensation_amount is not None else None
            ),
        )

    def terminate(self, *, now: datetime, on: date) -> None:
        self._require_status(OffboardingStatus.SETTLED, "offboarding.terminate")
        if self.last_working_day is None or on < self.last_working_day:
            raise InvalidTransition(
                "offboarding.terminate.before_last_working_day",
                details={"on": on.isoformat(), "last_working_day": str(self.last_working_day)},
            )
        self.status = OffboardingStatus.TERMINATED
        self.terminated_at = now
        self.termination_date = on
        self._record_event("offboarding.terminated", now, on=on.isoformat())

    def terminate_without_notice(self, *, now: datetime, on: date) -> None:
        self._require_status(OffboardingStatus.INITIATED, "offboarding.terminate_without_notice")
        if self.reason not in _IMMEDIATE_REASONS:
            raise InvalidTransition(
                "offboarding.terminate_without_notice.reason",
                details={"reason": self.reason.value},
            )
        self.status = OffboardingStatus.TERMINATED
        self.terminated_at = now
        self.termination_date = on
        self.settled_at = now
        self._record_event(
            "offboarding.terminated",
            now,
            on=on.isoformat(),
            reason=self.reason.value,
            without_notice=True,
        )

    def archive(self, *, now: datetime) -> None:
        self._require_status(OffboardingStatus.TERMINATED, "offboarding.archive")
        if not self._all_tasks_done():
            raise InvalidTransition(
                "offboarding.archive.tasks_open",
                details={"open": self.pending_task_count},
            )
        self.status = OffboardingStatus.ARCHIVED
        self.archived_at = now
        self._record_event("offboarding.archived", now)

    def withdraw(self, *, now: datetime, on: date) -> None:
        if self.reason is not OffboardingReason.RESIGNATION:
            raise InvalidTransition(
                "offboarding.withdraw.reason", details={"reason": self.reason.value}
            )
        if self.status not in {OffboardingStatus.INITIATED, OffboardingStatus.NOTICE_RUNNING}:
            raise InvalidTransition(
                "offboarding.withdraw.status", details={"status": self.status.value}
            )
        if self.withdrawal_deadline is None or on > self.withdrawal_deadline:
            raise WithdrawalClosed(
                "withdrawal_closed",
                details={
                    "deadline": (
                        self.withdrawal_deadline.isoformat()
                        if self.withdrawal_deadline is not None
                        else None
                    ),
                    "on": on.isoformat(),
                },
            )
        self.status = OffboardingStatus.CANCELLED
        self.withdrawal_received_on = on
        self.cancelled_at = now
        self._record_event("offboarding.cancelled", now, on=on.isoformat())

    def complete_task(
        self,
        task_id: UUID,
        *,
        now: datetime,
        actor_user_id: UUID | None,
    ) -> OffboardingTask:
        task = self._task(task_id)
        task.complete(now=now, actor_user_id=actor_user_id)
        if self.status is OffboardingStatus.NOTICE_RUNNING:
            self.start_handover(now=now)
        if self.status is OffboardingStatus.HANDOVER and task.task_type is TaskType.PAYROLL:
            self.settle(now=now)
        self._record_event(
            "task.completed",
            now,
            actor_id=actor_user_id,
            task_type=task.task_type.value,
            task_id=str(task.id),
            completed_by=str(actor_user_id) if actor_user_id is not None else None,
        )
        return task

    def auto_complete_task(
        self,
        task_type: TaskType,
        *,
        now: datetime,
        actor_user_id: UUID | None,
    ) -> OffboardingTask | None:
        """Complete the first open task of a type as a system action (access revocation)."""
        for task in self.tasks:
            if task.task_type is task_type and not task.is_done:
                task.complete(now=now, actor_user_id=actor_user_id)
                self._record_event(
                    "task.completed",
                    now,
                    actor_type="system" if actor_user_id is None else "user",
                    actor_id=actor_user_id,
                    task_type=task.task_type.value,
                    task_id=str(task.id),
                )
                return task
        return None

    def recompute_compensation(self, buckets: Sequence[LeaveBucket]) -> Decimal:
        """Update the frozen compensation days from the final balance buckets."""
        self.unused_leave_days = unused_leave_days(buckets)
        return self.unused_leave_days

    @property
    def pending_task_count(self) -> int:
        return sum(1 for task in self.tasks if not task.is_done)

    @property
    def is_active(self) -> bool:
        return self.status not in {
            OffboardingStatus.ARCHIVED,
            OffboardingStatus.CANCELLED,
        }

    def _all_tasks_done(self) -> bool:
        return all(task.status is OffboardingTaskStatus.DONE for task in self.tasks)

    def find_task(self, task_id: UUID) -> OffboardingTask | None:
        """Return one checklist item or None; the application maps None to 404."""
        return next((task for task in self.tasks if task.id == task_id), None)

    def _task(self, task_id: UUID) -> OffboardingTask:
        for task in self.tasks:
            if task.id == task_id:
                return task
        raise InvalidTransition("task.not_found", details={"task_id": str(task_id)})

    def _require_status(self, expected: OffboardingStatus, code: str) -> None:
        if self.status is not expected:
            raise InvalidTransition(code, details={"status": self.status.value})

    def _record_event(
        self,
        event_type: str,
        now: datetime,
        *,
        actor_type: str = "user",
        actor_id: UUID | None = None,
        **payload: object,
    ) -> None:
        _require_aware(now, "offboarding.now.naive")
        self.updated_at = now
        self.version += 1
        self.record(
            DomainEvent(
                event_id=new_id(),
                event_type=event_type,
                event_version=1,
                occurred_at=now,
                aggregate_type="offboarding_case",
                aggregate_id=self.id,
                aggregate_version=self.version,
                actor_type=actor_type,
                actor_id=(
                    actor_id
                    if actor_id is not None
                    else (self.initiated_by_user_id if actor_type == "user" else None)
                ),
                payload=dict(payload),
            )
        )

    @classmethod
    def reconstitute(cls, **values: Any) -> OffboardingCase:
        return cls(**values)


__all__ = ["OffboardingCase"]
