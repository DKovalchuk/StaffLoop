"""Offboarding case invariants and guards that the happy-path scenarios do not hit."""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal
from uuid import uuid4

import pytest

from staffloop.domain.offboarding import (
    LeaveBucket,
    NoticeResult,
    NoticeUnit,
    OffboardingCase,
    OffboardingReason,
    OffboardingStatus,
    TaskType,
)
from staffloop.domain.shared.errors import InvalidTransition, InvariantViolation
from tests.unit.domain.offboarding.test_case import resignation, settled_case

pytestmark = pytest.mark.unit

ORG = uuid4()
EMPLOYEE = uuid4()
USER = uuid4()
NOW = datetime(2026, 3, 2, 10, 0, tzinfo=UTC)


def raw_case(**overrides: object) -> OffboardingCase:
    values: dict[str, object] = {
        "id": uuid4(),
        "organization_id": ORG,
        "employee_id": EMPLOYEE,
        "case_no": "OFF-2026-900",
        "reason": OffboardingReason.RESIGNATION,
        "initiated_at": NOW,
        "initiated_by_user_id": USER,
        "created_at": NOW,
        "updated_at": NOW,
        "status": OffboardingStatus.INITIATED,
        "resignation_received_on": date(2026, 3, 2),
        "withdrawal_deadline": date(2026, 3, 9),
        "last_working_day": date(2026, 3, 16),
        "notice_start_date": date(2026, 3, 3),
    }
    values.update(overrides)
    return OffboardingCase.reconstitute(**values)


@pytest.mark.parametrize(
    ("overrides", "code"),
    [
        ({"reason": "resignation"}, "offboarding.reason.invalid"),
        ({"status": "initiated"}, "offboarding.status.invalid"),
        ({"case_no": " "}, "offboarding.case_no.empty"),
        ({"unused_leave_days": Decimal("-1")}, "offboarding.unused_leave_days.negative"),
        ({"currency": "EURO"}, "offboarding.currency.invalid"),
        ({"initiated_at": datetime(2026, 3, 2, 10, 0)}, "offboarding.initiated_at.naive"),
        ({"created_at": datetime(2026, 3, 2, 10, 0)}, "offboarding.created_at.naive"),
        ({"updated_at": datetime(2026, 3, 2, 10, 0)}, "offboarding.updated_at.naive"),
        ({"settled_at": datetime(2026, 3, 2, 10, 0)}, "offboarding.settled_at.naive"),
        ({"terminated_at": datetime(2026, 3, 2, 10, 0)}, "offboarding.terminated_at.naive"),
        ({"archived_at": datetime(2026, 3, 2, 10, 0)}, "offboarding.archived_at.naive"),
        ({"cancelled_at": datetime(2026, 3, 2, 10, 0)}, "offboarding.cancelled_at.naive"),
        (
            {
                "notice_start_date": date(2026, 3, 3),
                "last_working_day": date(2026, 3, 2),
            },
            "offboarding.last_working_day.before_notice_start",
        ),
        (
            {"resignation_received_on": None, "withdrawal_deadline": None},
            "offboarding.resignation.fields_required",
        ),
        (
            {
                "reason": OffboardingReason.PROBATION_FAIL,
                "resignation_received_on": None,
                "withdrawal_deadline": None,
                "notice_days": 14,
            },
            "offboarding.probation_fail.notice_forbidden",
        ),
        (
            {"status": OffboardingStatus.ARCHIVED},
            "offboarding.archived_at.required",
        ),
        (
            {"status": OffboardingStatus.CANCELLED},
            "offboarding.cancelled_fields.required",
        ),
        (
            {"status": OffboardingStatus.SETTLED},
            "offboarding.settled_at.required",
        ),
        (
            {"status": OffboardingStatus.TERMINATED},
            "offboarding.terminated_at.required",
        ),
        (
            {
                "status": OffboardingStatus.TERMINATED,
                "terminated_at": NOW,
            },
            "offboarding.settled_at.required",
        ),
    ],
)
def test_case_invariants_are_enforced(overrides: dict[str, object], code: str) -> None:
    with pytest.raises(InvariantViolation) as error:
        raw_case(**overrides)

    assert error.value.code == code


def test_task_links_and_sequences_are_validated() -> None:
    case_id = uuid4()
    task = resignation(case_id=case_id).tasks[0]
    with pytest.raises(InvariantViolation):
        raw_case(id=case_id, tasks=(object(),))
    with pytest.raises(InvariantViolation):
        raw_case(id=uuid4(), tasks=(task,))
    with pytest.raises(InvariantViolation):
        raw_case(id=case_id, tasks=(task, task))


def test_factories_refuse_invalid_notice_and_reasons() -> None:
    no_deadline = NoticeResult(
        rule_code="x",
        notice_days=0,
        notice_start=date(2026, 3, 3),
        last_calendar_day=date(2026, 3, 3),
        last_working_day=date(2026, 3, 3),
        withdrawal_deadline=None,
        legal_basis="x",
        notice_unit=NoticeUnit.CALENDAR_DAYS,
    )
    with pytest.raises(InvariantViolation):
        OffboardingCase.initiate_resignation(
            case_id=uuid4(),
            organization_id=ORG,
            employee_id=EMPLOYEE,
            case_no="OFF-1",
            submitted_on=date(2026, 3, 2),
            notice=no_deadline,
            unused_leave_days=Decimal("0"),
            currency="MDL",
            initiated_by_user_id=USER,
            now=NOW,
            tasks=(),
        )

    with pytest.raises(InvariantViolation):
        OffboardingCase.initiate_without_notice(
            case_id=uuid4(),
            organization_id=ORG,
            employee_id=EMPLOYEE,
            case_no="OFF-2",
            reason=OffboardingReason.RESIGNATION,
            on=date(2026, 3, 2),
            unused_leave_days=Decimal("0"),
            currency="MDL",
            initiated_by_user_id=USER,
            now=NOW,
            tasks=(),
        )
    with pytest.raises(InvariantViolation):
        OffboardingCase.initiate_by_agreement(
            case_id=uuid4(),
            organization_id=ORG,
            employee_id=EMPLOYEE,
            case_no="OFF-3",
            reason=OffboardingReason.RESIGNATION,
            last_working_day=date(2026, 3, 2),
            unused_leave_days=Decimal("0"),
            currency="MDL",
            initiated_by_user_id=USER,
            now=NOW,
            tasks=(),
        )


def test_start_notice_requires_the_notice_dates() -> None:
    case = raw_case(notice_start_date=None, last_working_day=None)

    with pytest.raises(InvariantViolation):
        case.start_notice(now=NOW)


def test_settle_refuses_negative_values() -> None:
    case = resignation()
    for task in case.tasks:
        if task.task_type in {TaskType.PAYROLL, TaskType.ACCESS_REVOCATION}:
            continue
        case.complete_task(task.id, now=NOW, actor_user_id=USER)
    assert case.status is OffboardingStatus.HANDOVER

    with pytest.raises(InvariantViolation):
        case.settle(now=NOW, unused_leave_days=Decimal("-1"))
    with pytest.raises(InvariantViolation):
        case.settle(now=NOW, compensation_amount=Decimal("-1"))


def test_terminate_without_notice_requires_an_immediate_reason() -> None:
    case = raw_case(
        reason=OffboardingReason.MUTUAL_AGREEMENT,
        resignation_received_on=None,
        withdrawal_deadline=None,
        notice_days=0,
    )

    with pytest.raises(InvalidTransition):
        case.terminate_without_notice(now=NOW, on=date(2026, 3, 16))


def test_withdraw_requires_a_live_case() -> None:
    case = settled_case()

    with pytest.raises(InvalidTransition) as error:
        case.withdraw(now=NOW, on=date(2026, 3, 9))
    assert error.value.code == "offboarding.withdraw.status"


def test_compensation_recompute_and_active_flag() -> None:
    case = resignation()
    days = case.recompute_compensation(
        [LeaveBucket(period_year=2026, entitlement_days=Decimal("10"), used_days=Decimal("4"))]
    )
    assert days == Decimal("6")
    assert case.is_active is True

    cancelled = raw_case(
        status=OffboardingStatus.CANCELLED,
        cancelled_at=NOW,
        withdrawal_received_on=date(2026, 3, 9),
    )
    assert cancelled.is_active is False


def test_unknown_task_is_rejected_and_find_task_returns_none() -> None:
    case = resignation()

    assert case.find_task(uuid4()) is None
    with pytest.raises(InvalidTransition) as error:
        case.complete_task(uuid4(), now=NOW, actor_user_id=USER)
    assert error.value.code == "task.not_found"


def test_auto_complete_task_returns_none_when_nothing_is_open() -> None:
    case = resignation()
    assert case.auto_complete_task(TaskType.PAYROLL, now=NOW, actor_user_id=None) is not None
    assert case.auto_complete_task(TaskType.PAYROLL, now=NOW, actor_user_id=None) is None
