"""Offboarding checklist item invariants and transitions."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

import pytest

from staffloop.domain.offboarding import (
    OffboardingTask,
    OffboardingTaskStatus,
    TaskType,
)
from staffloop.domain.shared.errors import InvalidTransition, InvariantViolation

pytestmark = pytest.mark.unit

NOW = datetime(2026, 6, 15, 9, 0, tzinfo=UTC)


def task(**overrides: object) -> OffboardingTask:
    values: dict[str, object] = {
        "id": uuid4(),
        "organization_id": uuid4(),
        "offboarding_case_id": uuid4(),
        "employee_id": uuid4(),
        "task_type": TaskType.HANDOVER,
        "title": "offboarding.task.handover",
        "sequence": 10,
        "created_at": NOW,
        "updated_at": NOW,
    }
    values.update(overrides)
    return OffboardingTask(**values)  # type: ignore[arg-type]


def test_valid_task_defaults_to_pending() -> None:
    item = task()

    assert item.status is OffboardingTaskStatus.PENDING
    assert item.is_done is False
    assert item.version == 0


@pytest.mark.parametrize(
    ("overrides", "code"),
    [
        ({"task_type": "handover"}, "lifecycle.task_type.invalid"),
        ({"status": "pending"}, "lifecycle.status.invalid"),
        ({"title": "  "}, "lifecycle.title.empty"),
        ({"sequence": -1}, "lifecycle.sequence.invalid"),
        (
            {"status": OffboardingTaskStatus.DONE},
            "lifecycle.completed_at.required",
        ),
        (
            {"status": OffboardingTaskStatus.BLOCKED},
            "lifecycle.blocked_reason.required",
        ),
        ({"created_at": datetime(2026, 6, 15, 9, 0)}, "lifecycle.created_at.naive"),
        ({"updated_at": datetime(2026, 6, 15, 9, 0)}, "lifecycle.updated_at.naive"),
        (
            {
                "status": OffboardingTaskStatus.DONE,
                "completed_at": datetime(2026, 6, 15, 9, 0),
            },
            "lifecycle.completed_at.naive",
        ),
        ({"due_at": datetime(2026, 6, 15, 9, 0)}, "lifecycle.due_at.naive"),
    ],
)
def test_invalid_task_fields_are_refused(overrides: dict[str, object], code: str) -> None:
    with pytest.raises(InvariantViolation) as error:
        task(**overrides)

    assert error.value.code == code


def test_start_moves_pending_or_blocked_to_in_progress() -> None:
    pending = task()
    pending.start(now=NOW)
    assert pending.status is OffboardingTaskStatus.IN_PROGRESS

    blocked = task(status=OffboardingTaskStatus.BLOCKED, blocked_reason="waiting")
    blocked.start(now=NOW)
    assert blocked.status is OffboardingTaskStatus.IN_PROGRESS
    assert blocked.blocked_reason is None

    with pytest.raises(InvalidTransition):
        pending.start(now=NOW)


def test_complete_writes_the_audit_fields() -> None:
    item = task()
    item.start(now=NOW)
    item.complete(now=NOW, actor_user_id=uuid4())

    assert item.status is OffboardingTaskStatus.DONE
    assert item.completed_at == NOW
    assert item.completed_by_user_id is not None
    assert item.version == 2

    with pytest.raises(InvalidTransition) as error:
        item.complete(now=NOW, actor_user_id=None)
    assert error.value.code == "task.already_done"


def test_blocked_task_cannot_be_completed_until_unblocked() -> None:
    item = task(status=OffboardingTaskStatus.IN_PROGRESS)
    item.block(now=NOW, reason="waiting for the badge")
    assert item.status is OffboardingTaskStatus.BLOCKED

    with pytest.raises(InvalidTransition) as error:
        item.complete(now=NOW, actor_user_id=None)
    assert error.value.code == "task.blocked"

    item.unblock(now=NOW)
    assert item.status is OffboardingTaskStatus.IN_PROGRESS
    assert item.blocked_reason is None
    with pytest.raises(InvalidTransition):
        item.unblock(now=NOW)


def test_block_requires_a_reason_and_a_started_or_pending_task() -> None:
    with pytest.raises(InvariantViolation):
        task().block(now=NOW, reason="  ")

    done = task(status=OffboardingTaskStatus.DONE, completed_at=NOW)
    with pytest.raises(InvalidTransition):
        done.block(now=NOW, reason="late")


def test_transitions_reject_naive_instants() -> None:
    naive = datetime(2026, 6, 15, 9, 0)
    with pytest.raises(InvariantViolation):
        task().start(now=naive)
    with pytest.raises(InvariantViolation):
        task().block(now=naive, reason="x")
    with pytest.raises(InvariantViolation):
        task(status=OffboardingTaskStatus.BLOCKED, blocked_reason="x").unblock(now=naive)
