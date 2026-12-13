"""Offboarding checklist item (SPEC/02 LifecycleTask, aggregate OffboardingCase)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID

from staffloop.domain.offboarding.enums import OffboardingTaskStatus, TaskType
from staffloop.domain.shared.entity import Entity
from staffloop.domain.shared.errors import InvalidTransition, InvariantViolation


def _require_aware(value: datetime, code: str) -> None:
    if value.tzinfo is None or value.utcoffset() is None:
        raise InvariantViolation(code)


@dataclass(eq=False, kw_only=True)
class OffboardingTask(Entity[UUID]):
    """One handover/revocation/payroll checklist item owned by a named user."""

    organization_id: UUID
    offboarding_case_id: UUID
    employee_id: UUID
    task_type: TaskType
    title: str
    sequence: int
    created_at: datetime
    updated_at: datetime
    status: OffboardingTaskStatus = OffboardingTaskStatus.PENDING
    description: str | None = None
    assigned_user_id: UUID | None = None
    due_at: datetime | None = None
    completed_at: datetime | None = None
    completed_by_user_id: UUID | None = None
    blocked_reason: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.task_type, TaskType):
            raise InvariantViolation("lifecycle.task_type.invalid")
        if not isinstance(self.status, OffboardingTaskStatus):
            raise InvariantViolation("lifecycle.status.invalid")
        if not self.title.strip():
            raise InvariantViolation("lifecycle.title.empty")
        if not isinstance(self.sequence, int) or self.sequence < 0:
            raise InvariantViolation("lifecycle.sequence.invalid")
        if self.status is OffboardingTaskStatus.DONE and self.completed_at is None:
            raise InvariantViolation("lifecycle.completed_at.required")
        if self.status is OffboardingTaskStatus.BLOCKED and not self.blocked_reason:
            raise InvariantViolation("lifecycle.blocked_reason.required")
        _require_aware(self.created_at, "lifecycle.created_at.naive")
        _require_aware(self.updated_at, "lifecycle.updated_at.naive")
        if self.completed_at is not None:
            _require_aware(self.completed_at, "lifecycle.completed_at.naive")
        if self.due_at is not None:
            _require_aware(self.due_at, "lifecycle.due_at.naive")

    @property
    def is_done(self) -> bool:
        return self.status is OffboardingTaskStatus.DONE

    def start(self, *, now: datetime) -> None:
        if self.status not in {OffboardingTaskStatus.PENDING, OffboardingTaskStatus.BLOCKED}:
            raise InvalidTransition("lifecycle.start", details={"status": self.status.value})
        self._require_aware(now)
        self.status = OffboardingTaskStatus.IN_PROGRESS
        self.blocked_reason = None
        self._touch(now)

    def complete(self, *, now: datetime, actor_user_id: UUID | None) -> None:
        if self.status is OffboardingTaskStatus.DONE:
            raise InvalidTransition("task.already_done", details={"task_id": str(self.id)})
        if self.status is OffboardingTaskStatus.BLOCKED:
            raise InvalidTransition("task.blocked", details={"task_id": str(self.id)})
        self._require_aware(now)
        self.status = OffboardingTaskStatus.DONE
        self.completed_at = now
        self.completed_by_user_id = actor_user_id
        self.blocked_reason = None
        self._touch(now)

    def block(self, *, now: datetime, reason: str) -> None:
        if self.status not in {OffboardingTaskStatus.IN_PROGRESS, OffboardingTaskStatus.PENDING}:
            raise InvalidTransition("lifecycle.block", details={"status": self.status.value})
        if not reason.strip():
            raise InvariantViolation("lifecycle.blocked_reason.required")
        self._require_aware(now)
        self.status = OffboardingTaskStatus.BLOCKED
        self.blocked_reason = reason.strip()
        self._touch(now)

    def unblock(self, *, now: datetime) -> None:
        if self.status is not OffboardingTaskStatus.BLOCKED:
            raise InvalidTransition("lifecycle.unblock", details={"status": self.status.value})
        self._require_aware(now)
        self.status = OffboardingTaskStatus.IN_PROGRESS
        self.blocked_reason = None
        self._touch(now)

    def _touch(self, now: datetime) -> None:
        self.updated_at = now
        self.version += 1

    @staticmethod
    def _require_aware(now: datetime) -> None:
        _require_aware(now, "lifecycle.now.naive")

    @classmethod
    def reconstitute(cls, **values: Any) -> OffboardingTask:
        return cls(**values)


__all__ = ["OffboardingTask"]
