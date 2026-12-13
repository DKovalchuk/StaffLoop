"""Deterministic offboarding checklist (SPEC/02 LifecycleTask, AC-05).

Task titles are i18n keys, not prose: the seeded demo rows keep their SPEC/06 prose, while
tasks created by a new resignation store keys that T12 resolves for ru/ro/en. Due instants
are derived from the last working day and the business timezone of ``now``.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from uuid import UUID

from staffloop.domain.offboarding.enums import TaskType
from staffloop.domain.offboarding.tasks import OffboardingTask
from staffloop.domain.shared.errors import InvariantViolation
from staffloop.domain.shared.ids import new_id


@dataclass(frozen=True, slots=True)
class OffboardingTaskSpec:
    key: str
    task_type: TaskType
    sequence: int
    owner_role: str
    due_offset_days: int
    due_hour: int

    def __post_init__(self) -> None:
        if self.sequence < 0:
            raise InvariantViolation("lifecycle.sequence.invalid")
        if self.owner_role not in {"manager", "hr", "accountant"}:
            raise InvariantViolation("lifecycle.owner_role.invalid")
        if not 0 <= self.due_hour <= 23:
            raise InvariantViolation("lifecycle.due_hour.invalid")


OFFBOARDING_CHECKLIST: tuple[OffboardingTaskSpec, ...] = (
    OffboardingTaskSpec(
        key="offboarding.task.cancel_pending_requests",
        task_type=TaskType.OTHER,
        sequence=5,
        owner_role="hr",
        due_offset_days=0,
        due_hour=18,
    ),
    OffboardingTaskSpec(
        key="offboarding.task.handover",
        task_type=TaskType.HANDOVER,
        sequence=10,
        owner_role="manager",
        due_offset_days=-3,
        due_hour=18,
    ),
    OffboardingTaskSpec(
        key="offboarding.task.access_revocation",
        task_type=TaskType.ACCESS_REVOCATION,
        sequence=20,
        owner_role="hr",
        due_offset_days=0,
        due_hour=23,
    ),
    OffboardingTaskSpec(
        key="offboarding.task.exit_interview",
        task_type=TaskType.EXIT_INTERVIEW,
        sequence=30,
        owner_role="hr",
        due_offset_days=-3,
        due_hour=17,
    ),
    OffboardingTaskSpec(
        key="offboarding.task.final_settlement",
        task_type=TaskType.PAYROLL,
        sequence=40,
        owner_role="accountant",
        due_offset_days=1,
        due_hour=12,
    ),
    OffboardingTaskSpec(
        key="offboarding.task.asset_return",
        task_type=TaskType.ASSET_RETURN,
        sequence=50,
        owner_role="hr",
        due_offset_days=0,
        due_hour=17,
    ),
)


def build_offboarding_checklist(
    *,
    case_id: UUID,
    organization_id: UUID,
    employee_id: UUID,
    now: datetime,
    last_working_day: date,
    owners: Mapping[str, UUID | None],
) -> tuple[OffboardingTask, ...]:
    """Build the six checklist tasks with resolved owners and due instants."""
    if now.tzinfo is None:
        raise InvariantViolation("lifecycle.now.naive")
    tasks: list[OffboardingTask] = []
    for spec in OFFBOARDING_CHECKLIST:
        due_date = last_working_day + timedelta(days=spec.due_offset_days)
        due_at = datetime.combine(
            due_date,
            time(hour=spec.due_hour),
            tzinfo=now.tzinfo,
        )
        tasks.append(
            OffboardingTask(
                id=new_id(),
                organization_id=organization_id,
                offboarding_case_id=case_id,
                employee_id=employee_id,
                task_type=spec.task_type,
                title=spec.key,
                sequence=spec.sequence,
                assigned_user_id=owners.get(spec.owner_role),
                due_at=due_at,
                created_at=now,
                updated_at=now,
            )
        )
    return tuple(sorted(tasks, key=lambda task: task.sequence))


__all__ = [
    "OFFBOARDING_CHECKLIST",
    "OffboardingTaskSpec",
    "build_offboarding_checklist",
]
