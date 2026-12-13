"""Offboarding case aggregate: notice, checklist, settlement, revocation, archive (AC-05)."""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal
from uuid import UUID, uuid4

import pytest

from staffloop.domain.offboarding import (
    LeaveBucket,
    NoticeResult,
    NoticeUnit,
    OffboardingCase,
    OffboardingReason,
    OffboardingStatus,
    OffboardingTask,
    OffboardingTaskStatus,
    TaskType,
    build_offboarding_checklist,
    unused_leave_days,
)
from staffloop.domain.shared.errors import InvalidTransition

pytestmark = pytest.mark.unit

ORG = uuid4()
EMPLOYEE = uuid4()
USER = uuid4()
MANAGER = uuid4()
HR = uuid4()
ACCOUNTANT = uuid4()
NOW = datetime(2026, 3, 2, 10, 0, tzinfo=UTC)


def notice(
    *,
    notice_start: date = date(2026, 3, 3),
    last_calendar_day: date = date(2026, 3, 16),
    last_working_day: date = date(2026, 3, 16),
    withdrawal_deadline: date | None = date(2026, 3, 9),
    notice_days: int = 14,
) -> NoticeResult:
    return NoticeResult(
        rule_code="NR-RESIGNATION-EMPLOYEE",
        notice_days=notice_days,
        notice_start=notice_start,
        last_calendar_day=last_calendar_day,
        last_working_day=last_working_day,
        withdrawal_deadline=withdrawal_deadline,
        legal_basis="Codul muncii art. 85",
        notice_unit=NoticeUnit.CALENDAR_DAYS,
        configured_notice_days=notice_days,
    )


def tasks(
    *,
    case_id: UUID,
    last_working_day: date = date(2026, 3, 16),
) -> tuple[OffboardingTask, ...]:
    return build_offboarding_checklist(
        case_id=case_id,
        organization_id=ORG,
        employee_id=EMPLOYEE,
        now=NOW,
        last_working_day=last_working_day,
        owners={"manager": MANAGER, "hr": HR, "accountant": ACCOUNTANT},
    )


def resignation(*, case_id: UUID | None = None) -> OffboardingCase:
    case_id = case_id or uuid4()
    return OffboardingCase.initiate_resignation(
        case_id=case_id,
        organization_id=ORG,
        employee_id=EMPLOYEE,
        case_no="OFF-2026-100",
        submitted_on=date(2026, 3, 2),
        notice=notice(),
        unused_leave_days=Decimal("6"),
        currency="MDL",
        initiated_by_user_id=USER,
        now=NOW,
        tasks=tasks(case_id=case_id),
    )


def settled_case() -> OffboardingCase:
    case = resignation()
    for task in case.tasks:
        if task.task_type in {TaskType.PAYROLL, TaskType.ACCESS_REVOCATION}:
            continue
        case.complete_task(task.id, now=NOW, actor_user_id=task.assigned_user_id or USER)
    payroll = next(task for task in case.tasks if task.task_type is TaskType.PAYROLL)
    case.complete_task(payroll.id, now=NOW, actor_user_id=ACCOUNTANT)
    assert case.status is OffboardingStatus.SETTLED
    return case


def test_resignation_starts_notice_with_a_complete_checklist() -> None:
    case = resignation()

    assert case.status is OffboardingStatus.NOTICE_RUNNING
    assert case.notice_start_date == date(2026, 3, 3)
    assert case.last_working_day == date(2026, 3, 16)
    assert case.resignation_received_on == date(2026, 3, 2)
    assert case.withdrawal_deadline == date(2026, 3, 9)
    assert case.unused_leave_days == Decimal("6")
    assert len(case.tasks) == 6
    assert {task.task_type for task in case.tasks} == {
        TaskType.OTHER,
        TaskType.HANDOVER,
        TaskType.ACCESS_REVOCATION,
        TaskType.EXIT_INTERVIEW,
        TaskType.PAYROLL,
        TaskType.ASSET_RETURN,
    }
    assert {task.sequence for task in case.tasks} == {5, 10, 20, 30, 40, 50}
    assert all(task.status is OffboardingTaskStatus.PENDING for task in case.tasks)
    assert all(task.assigned_user_id is not None for task in case.tasks)
    events = [event.event_type for event in case.pull_events()]
    assert events == ["offboarding.initiated", "offboarding.notice_started"]


def test_probation_failure_is_terminated_immediately_without_notice() -> None:
    case_id = uuid4()
    case = OffboardingCase.initiate_without_notice(
        case_id=case_id,
        organization_id=ORG,
        employee_id=EMPLOYEE,
        case_no="OFF-2026-101",
        reason=OffboardingReason.PROBATION_FAIL,
        on=date(2026, 4, 10),
        unused_leave_days=Decimal("4.5"),
        currency="MDL",
        initiated_by_user_id=USER,
        now=NOW,
        tasks=tasks(case_id=case_id, last_working_day=date(2026, 4, 10)),
    )

    assert case.status is OffboardingStatus.TERMINATED
    assert case.notice_days == 0
    assert case.notice_start_date is None
    assert case.withdrawal_deadline is None
    assert case.termination_date == date(2026, 4, 10)
    assert case.unused_leave_days == Decimal("4.5")
    assert [event.event_type for event in case.pull_events()] == [
        "offboarding.initiated",
        "offboarding.terminated",
    ]


def test_mutual_agreement_starts_a_zero_day_notice() -> None:
    case_id = uuid4()
    case = OffboardingCase.initiate_by_agreement(
        case_id=case_id,
        organization_id=ORG,
        employee_id=EMPLOYEE,
        case_no="OFF-2026-102",
        reason=OffboardingReason.MUTUAL_AGREEMENT,
        last_working_day=date(2026, 6, 19),
        unused_leave_days=Decimal("0"),
        currency="MDL",
        initiated_by_user_id=USER,
        now=NOW,
        tasks=tasks(case_id=case_id, last_working_day=date(2026, 6, 19)),
    )

    assert case.status is OffboardingStatus.NOTICE_RUNNING
    assert case.notice_days == 0
    assert case.last_working_day == date(2026, 6, 19)


def test_completing_handover_tasks_and_payroll_settles_the_case() -> None:
    case = resignation()
    for task in case.tasks:
        if task.task_type is TaskType.PAYROLL:
            continue
        case.complete_task(task.id, now=NOW, actor_user_id=task.assigned_user_id or USER)

    assert case.status is OffboardingStatus.HANDOVER
    payroll = next(task for task in case.tasks if task.task_type is TaskType.PAYROLL)
    case.complete_task(payroll.id, now=NOW, actor_user_id=ACCOUNTANT)

    assert case.status is OffboardingStatus.SETTLED
    assert case.settled_at is not None
    assert case.compensation_amount is None
    events = [event.event_type for event in case.pull_events()]
    assert "offboarding.handover_started" in events
    assert "offboarding.settled" in events


def test_termination_requires_settlement_and_the_last_working_day() -> None:
    case = resignation()
    with pytest.raises(InvalidTransition):
        case.terminate(now=NOW, on=date(2026, 3, 16))

    settled = settled_case()
    with pytest.raises(InvalidTransition):
        settled.terminate(now=NOW, on=date(2026, 3, 15))

    settled.terminate(now=datetime(2026, 3, 16, 18, 0, tzinfo=UTC), on=date(2026, 3, 16))
    assert settled.status is OffboardingStatus.TERMINATED
    assert settled.terminated_at is not None
    assert settled.termination_date == date(2026, 3, 16)


def test_archive_requires_every_task_done() -> None:
    case = settled_case()
    case.terminate(now=datetime(2026, 3, 16, 18, 0, tzinfo=UTC), on=date(2026, 3, 16))

    with pytest.raises(InvalidTransition) as error:
        case.archive(now=datetime(2026, 3, 17, 9, 0, tzinfo=UTC))
    assert error.value.code == "offboarding.archive.tasks_open"

    case.auto_complete_task(
        TaskType.ACCESS_REVOCATION,
        now=datetime(2026, 3, 16, 18, 0, tzinfo=UTC),
        actor_user_id=None,
    )
    case.archive(now=datetime(2026, 3, 17, 9, 0, tzinfo=UTC))

    assert case.status is OffboardingStatus.ARCHIVED
    assert case.archived_at is not None


def test_settle_and_archive_from_wrong_states_are_refused() -> None:
    case = resignation()
    with pytest.raises(InvalidTransition):
        case.settle(now=NOW)

    settled = settled_case()
    with pytest.raises(InvalidTransition):
        settled.archive(now=NOW)


def test_withdrawal_within_the_window_cancels_the_case() -> None:
    case = resignation()

    case.withdraw(now=datetime(2026, 3, 9, 12, 0, tzinfo=UTC), on=date(2026, 3, 9))

    assert case.status is OffboardingStatus.CANCELLED
    assert case.cancelled_at is not None
    assert case.withdrawal_received_on == date(2026, 3, 9)
    assert [event.event_type for event in case.pull_events()][-1] == "offboarding.cancelled"


def test_withdrawal_after_the_deadline_is_refused() -> None:
    case = resignation()

    with pytest.raises(Exception) as error:
        case.withdraw(now=datetime(2026, 3, 10, 12, 0, tzinfo=UTC), on=date(2026, 3, 10))

    assert getattr(error.value, "code", "") == "withdrawal_closed"
    assert case.status is OffboardingStatus.NOTICE_RUNNING


def test_withdrawal_of_a_non_resignation_case_is_refused() -> None:
    case_id = uuid4()
    case = OffboardingCase.initiate_by_agreement(
        case_id=case_id,
        organization_id=ORG,
        employee_id=EMPLOYEE,
        case_no="OFF-2026-103",
        reason=OffboardingReason.MUTUAL_AGREEMENT,
        last_working_day=date(2026, 6, 19),
        unused_leave_days=Decimal("0"),
        currency="MDL",
        initiated_by_user_id=USER,
        now=NOW,
        tasks=tasks(case_id=case_id, last_working_day=date(2026, 6, 19)),
    )

    with pytest.raises(InvalidTransition):
        case.withdraw(now=NOW, on=date(2026, 3, 9))


def test_unused_leave_compensation_uses_every_bucket() -> None:
    days = unused_leave_days(
        [
            LeaveBucket(period_year=2025, entitlement_days=Decimal("5")),
            LeaveBucket(period_year=2026, entitlement_days=Decimal("28"), used_days=Decimal("3")),
        ]
    )

    assert days == Decimal("30")
