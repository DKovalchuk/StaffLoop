"""Onboarding checklist created atomically with the employee (SPEC/02 INV-HIRE-01).

Task titles are stored as i18n keys, not prose: no user-facing text lives in Python
(AGENTS §7). T12 adds the ru/ro/en catalogs and the renderer resolves the keys; the API view
exposes ``title`` verbatim until then, which is a key, not a localized sentence.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Any
from uuid import UUID

from staffloop.domain.shared.errors import InvariantViolation


class LifecycleTaskStatus(StrEnum):
    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    DONE = "done"
    BLOCKED = "blocked"


@dataclass(frozen=True, slots=True)
class OnboardingTaskSpec:
    key: str
    task_type: str
    sequence: int


ONBOARDING_CHECKLIST: tuple[OnboardingTaskSpec, ...] = (
    OnboardingTaskSpec(key="hiring.onboarding.task.cim_signed", task_type="document", sequence=1),
    OnboardingTaskSpec(
        key="hiring.onboarding.task.account_created", task_type="onboarding", sequence=2
    ),
    OnboardingTaskSpec(
        key="hiring.onboarding.task.payroll_registered", task_type="onboarding", sequence=3
    ),
)


@dataclass(eq=False, kw_only=True)
class OnboardingTask:
    """One pending onboarding checklist item for a new employee."""

    id: UUID
    organization_id: UUID
    employee_id: UUID
    task_type: str
    title: str
    sequence: int
    created_at: datetime
    updated_at: datetime
    status: LifecycleTaskStatus = LifecycleTaskStatus.PENDING
    assigned_user_id: UUID | None = None
    due_at: datetime | None = None
    completed_at: datetime | None = None
    blocked_reason: str | None = None
    version: int = 0

    def __post_init__(self) -> None:
        if self.task_type not in {
            "onboarding",
            "offboarding",
            "handover",
            "document",
            "access_revocation",
            "payroll",
            "exit_interview",
            "asset_return",
            "other",
        }:
            raise InvariantViolation("lifecycle.task_type.invalid")
        if self.sequence < 1:
            raise InvariantViolation("lifecycle.sequence.invalid")
        if self.status is LifecycleTaskStatus.DONE and self.completed_at is None:
            raise InvariantViolation("lifecycle.completed_at.required")
        if self.status is LifecycleTaskStatus.BLOCKED and not self.blocked_reason:
            raise InvariantViolation("lifecycle.blocked_reason.required")

    @classmethod
    def create(
        cls,
        *,
        task_id: UUID,
        organization_id: UUID,
        employee_id: UUID,
        spec: OnboardingTaskSpec,
        now: datetime,
        assigned_user_id: UUID | None = None,
        due_at: datetime | None = None,
    ) -> OnboardingTask:
        return cls(
            id=task_id,
            organization_id=organization_id,
            employee_id=employee_id,
            task_type=spec.task_type,
            title=spec.key,
            sequence=spec.sequence,
            assigned_user_id=assigned_user_id,
            due_at=due_at,
            created_at=now,
            updated_at=now,
        )

    @classmethod
    def reconstitute(cls, **values: Any) -> OnboardingTask:
        return cls(**values)
