"""Offboarding persistence: mappers, repositories, rules and agent-token revocation (T09)."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import date, datetime
from decimal import Decimal
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from staffloop.bootstrap.seed import seed_all
from staffloop.bootstrap.seed.employment import employee_id
from staffloop.bootstrap.seed.personas import ORG_ID, user_id
from staffloop.domain.offboarding import (
    LeaveBucket,
    NoticeResult,
    NoticeUnit,
    OffboardingCase,
    OffboardingReason,
    OffboardingStatus,
    OffboardingTaskStatus,
    PositionKind,
    TaskType,
    build_offboarding_checklist,
    calculate_notice,
    unused_leave_days,
)
from staffloop.domain.shared.errors import ConcurrencyConflict
from staffloop.infrastructure.availability.calendars import load_holiday_calendar
from staffloop.infrastructure.db.repositories.offboarding import (
    SqlAgentTokenRepository,
    SqlCompensationRuleRepository,
    SqlNoticeRuleRepository,
    SqlOffboardingRepository,
)
from staffloop.infrastructure.db.uow import SqlUnitOfWorkFactory
from tests.integration.support import MigratedDb

pytestmark = pytest.mark.integration

LOCAL = ZoneInfo("Europe/Chisinau")
NOW = datetime(2026, 6, 15, 9, 0, tzinfo=LOCAL)
ORG = ORG_ID
CALENDAR = load_holiday_calendar(2026)


@pytest.fixture
def seeded(migrated_db: MigratedDb) -> MigratedDb:
    seed_all(migrated_db.engine)
    return migrated_db


@pytest.fixture
def session(seeded: MigratedDb) -> Iterator[Session]:
    with Session(seeded.engine) as value:
        yield value


def _notice() -> NoticeResult:
    return NoticeResult(
        rule_code="NR-RESIGNATION-EMPLOYEE",
        notice_days=14,
        notice_start=date(2026, 6, 16),
        last_calendar_day=date(2026, 6, 29),
        last_working_day=date(2026, 6, 29),
        withdrawal_deadline=date(2026, 6, 22),
        legal_basis="Codul muncii art. 85",
        notice_unit=NoticeUnit.CALENDAR_DAYS,
        configured_notice_days=14,
    )


def _case(
    *,
    employee_index: int = 6,
    case_no: str = "OFF-2026-100",
    last_working_day: date = date(2026, 6, 29),
) -> OffboardingCase:
    case_id = uuid4()
    tasks = build_offboarding_checklist(
        case_id=case_id,
        organization_id=ORG,
        employee_id=employee_id(employee_index),
        now=NOW,
        last_working_day=last_working_day,
        owners={"manager": user_id(4), "hr": user_id(1), "accountant": user_id(12)},
    )
    notice = _notice()
    if last_working_day != notice.last_working_day:
        notice = NoticeResult(
            rule_code=notice.rule_code,
            notice_days=14,
            notice_start=date(2026, 6, 16),
            last_calendar_day=last_working_day,
            last_working_day=last_working_day,
            withdrawal_deadline=date(2026, 6, 22),
            legal_basis=notice.legal_basis,
            notice_unit=notice.notice_unit,
            configured_notice_days=14,
        )
    return OffboardingCase.initiate_resignation(
        case_id=case_id,
        organization_id=ORG,
        employee_id=employee_id(employee_index),
        case_no=case_no,
        submitted_on=date(2026, 6, 15),
        notice=notice,
        unused_leave_days=Decimal("6"),
        currency="MDL",
        initiated_by_user_id=user_id(employee_index),
        now=NOW,
        tasks=tasks,
    )


def _settle(case: OffboardingCase) -> OffboardingCase:
    for task in case.tasks:
        if task.task_type in {TaskType.PAYROLL, TaskType.ACCESS_REVOCATION}:
            continue
        case.complete_task(task.id, now=NOW, actor_user_id=user_id(1))
    payroll = next(task for task in case.tasks if task.task_type is TaskType.PAYROLL)
    case.complete_task(payroll.id, now=NOW, actor_user_id=user_id(12))
    assert case.status is OffboardingStatus.SETTLED
    return case


def test_case_and_task_round_trip(session: Session) -> None:
    repo = SqlOffboardingRepository(session)
    case = _case()

    repo.add(case)
    loaded = repo.get(case.id)
    assert loaded is not None
    assert loaded.case_no == "OFF-2026-100"
    assert loaded.status is OffboardingStatus.NOTICE_RUNNING
    assert loaded.reason is OffboardingReason.RESIGNATION
    assert loaded.unused_leave_days == Decimal("6.00")
    assert len(loaded.tasks) == 6
    assert {task.sequence for task in loaded.tasks} == {5, 10, 20, 30, 40, 50}
    assert loaded.tasks[0].status is OffboardingTaskStatus.PENDING

    task = next(item for item in loaded.tasks if item.task_type is TaskType.HANDOVER)
    version = loaded.version
    loaded.complete_task(task.id, now=NOW, actor_user_id=user_id(4))
    repo.save(loaded, expected_version=version)

    refreshed = repo.get(case.id)
    assert refreshed is not None
    handover = next(item for item in refreshed.tasks if item.task_type is TaskType.HANDOVER)
    assert handover.status is OffboardingTaskStatus.DONE
    assert refreshed.status is OffboardingStatus.HANDOVER
    with pytest.raises(ConcurrencyConflict):
        repo.save(refreshed, expected_version=version)


def test_active_list_count_and_case_number(session: Session) -> None:
    repo = SqlOffboardingRepository(session)
    assert repo.next_case_no(organization_id=ORG, year=2026) == "OFF-2026-002"

    first = _case(case_no="OFF-2026-002")
    repo.add(first)
    assert repo.active_for_employee(employee_id(6)) is not None
    assert repo.active_for_employee(employee_id(6)).id == first.id  # type: ignore[union-attr]
    assert repo.next_case_no(organization_id=ORG, year=2026) == "OFF-2026-003"

    cases = repo.list_for_organization(ORG)
    assert len(cases) == 2
    assert repo.count_for_organization(ORG) == 2
    assert len(repo.list_for_organization(ORG, statuses=["notice_running"])) == 2
    assert len(repo.list_for_organization(ORG, employee_id=employee_id(9))) == 1
    assert len(repo.list_for_organization(ORG, page=2, page_size=1)) == 1


def test_due_processing_and_pending_request_count(session: Session) -> None:
    repo = SqlOffboardingRepository(session)
    case = _case(case_no="OFF-2026-004")
    repo.add(case)
    version_after_add = case.version
    settled = _settle(case)
    repo.save(settled, expected_version=version_after_add)

    due = repo.due_for_processing(on_date=date(2026, 6, 29))
    assert [item.id for item in due] == [case.id]
    assert repo.due_for_processing(on_date=date(2026, 6, 28)) == ()

    assert repo.pending_request_count(employee_id(5)) == 1
    assert repo.pending_request_count(employee_id(6)) == 0


def test_employee_user_and_balances(session: Session) -> None:
    repo = SqlOffboardingRepository(session)

    assert repo.user_for_employee(employee_id(6)) == user_id(6)
    assert repo.user_for_employee(uuid4()) is None
    buckets = repo.annual_leave_buckets(employee_id(6))
    assert buckets
    assert all(isinstance(bucket, LeaveBucket) for bucket in buckets)
    assert unused_leave_days(buckets) >= 0


def test_notice_and_compensation_rules(session: Session) -> None:
    notice_rules = SqlNoticeRuleRepository(session)
    compensation_rules = SqlCompensationRuleRepository(session)

    rules = notice_rules.list_active(ORG)
    assert len(rules) == 5
    assert {rule.position_kind for rule in rules} >= {
        PositionKind.EMPLOYEE,
        PositionKind.HEAD_OF_UNIT,
    }
    assert rules[-1].legal_basis

    compensation = compensation_rules.get_unused_leave(ORG, on_date=date(2026, 6, 15))
    assert compensation is not None
    assert compensation.method == "unused_leave"
    assert compensation.code == "CR-UNUSED-LEAVE"
    assert compensation_rules.get_unused_leave(ORG, on_date=date(2025, 1, 1)) is None


def test_agent_tokens_are_revoked_once(seeded: MigratedDb, session: Session) -> None:
    with seeded.engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO agent_tokens (id, organization_id, user_id, name, token_prefix, "
                "token_hash, status, expires_at, created_at, updated_at) "
                "VALUES (:id, :org, :user, 'demo', 'sl_agent_test', :hash, 'active', "
                "'2026-12-01T00:00:00Z', '2026-06-01T00:00:00Z', '2026-06-01T00:00:00Z')"
            ),
            {"id": uuid4(), "org": ORG, "user": user_id(6), "hash": "c" * 64},
        )
    repo = SqlAgentTokenRepository(session)

    assert repo.count_active_for_user(user_id(6)) == 1
    assert repo.revoke_for_user(user_id(6), now=NOW, revoked_by_user_id=user_id(1)) == 1
    session.commit()
    assert repo.count_active_for_user(user_id(6)) == 0
    assert repo.revoke_for_user(user_id(6), now=NOW, revoked_by_user_id=None) == 0


def test_notice_calculator_uses_the_seeded_rules(seeded: MigratedDb, session: Session) -> None:
    rules = SqlNoticeRuleRepository(session).list_active(ORG)
    with SqlUnitOfWorkFactory(seeded.engine)() as uow:
        snapshot = uow.request_read.employee_snapshot(employee_id(6), on_date=date(2026, 6, 15))
    assert snapshot is not None
    result = calculate_notice(
        reason=OffboardingReason.RESIGNATION,
        ground="standard",
        submitted_on=date(2026, 6, 15),
        position_kind=PositionKind.EMPLOYEE,
        rules=rules,
        calendars={2026: CALENDAR},
        schedule=snapshot.schedule,
    )
    assert result.last_working_day == date(2026, 6, 29)
    assert result.notice_days == 14
