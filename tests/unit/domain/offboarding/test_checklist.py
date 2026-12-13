"""Offboarding checklist spec validation and due-instant construction."""

from __future__ import annotations

from datetime import UTC, date, datetime
from uuid import uuid4

import pytest

from staffloop.domain.offboarding import TaskType
from staffloop.domain.offboarding.checklist import (
    OFFBOARDING_CHECKLIST,
    OffboardingTaskSpec,
    build_offboarding_checklist,
)
from staffloop.domain.shared.errors import InvariantViolation

pytestmark = pytest.mark.unit

NOW = datetime(2026, 6, 8, 15, 0, tzinfo=UTC)


def spec(**overrides: object) -> OffboardingTaskSpec:
    values: dict[str, object] = {
        "key": "offboarding.task.handover",
        "task_type": TaskType.HANDOVER,
        "sequence": 10,
        "owner_role": "manager",
        "due_offset_days": 0,
        "due_hour": 18,
    }
    values.update(overrides)
    return OffboardingTaskSpec(**values)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("overrides", "code"),
    [
        ({"sequence": -1}, "lifecycle.sequence.invalid"),
        ({"owner_role": "owner"}, "lifecycle.owner_role.invalid"),
        ({"due_hour": 24}, "lifecycle.due_hour.invalid"),
    ],
)
def test_checklist_spec_is_validated(overrides: dict[str, object], code: str) -> None:
    with pytest.raises(InvariantViolation) as error:
        spec(**overrides)

    assert error.value.code == code


def test_checklist_is_six_ordered_tasks_with_resolved_owners() -> None:
    case_id = uuid4()
    owners = {"manager": uuid4(), "hr": uuid4(), "accountant": uuid4()}

    tasks = build_offboarding_checklist(
        case_id=case_id,
        organization_id=uuid4(),
        employee_id=uuid4(),
        now=NOW,
        last_working_day=date(2026, 6, 22),
        owners=owners,
    )

    assert [task.sequence for task in tasks] == [5, 10, 20, 30, 40, 50]
    assert len(OFFBOARDING_CHECKLIST) == 6
    assert all(task.offboarding_case_id == case_id for task in tasks)
    assert all(task.assigned_user_id is not None for task in tasks)
    handover = next(task for task in tasks if task.task_type is TaskType.HANDOVER)
    assert handover.due_at == datetime(2026, 6, 19, 18, 0, tzinfo=UTC)


def test_checklist_refuses_a_naive_instant() -> None:
    with pytest.raises(InvariantViolation):
        build_offboarding_checklist(
            case_id=uuid4(),
            organization_id=uuid4(),
            employee_id=uuid4(),
            now=datetime(2026, 6, 8, 15, 0),
            last_working_day=date(2026, 6, 22),
            owners={},
        )


def test_missing_owner_role_leaves_the_task_unassigned() -> None:
    tasks = build_offboarding_checklist(
        case_id=uuid4(),
        organization_id=uuid4(),
        employee_id=uuid4(),
        now=NOW,
        last_working_day=date(2026, 6, 22),
        owners={"manager": uuid4()},
    )

    assert tasks[0].assigned_user_id is None
