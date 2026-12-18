"""AC-05 offboarding acceptance at the application boundary."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import text

from staffloop.application.offboarding import (
    CompleteOffboardingTask,
    InitiateSeparation,
    ProcessOffboarding,
    SubmitResignation,
    WithdrawResignation,
)
from staffloop.bootstrap.seed.personas import user_id
from staffloop.core.clock import FixedClock
from staffloop.domain.offboarding import OffboardingReason
from staffloop.infrastructure.availability.calendars import load_holiday_calendar
from staffloop.infrastructure.db.uow import SqlUnitOfWorkFactory
from tests.integration.support import MigratedDb

pytestmark = pytest.mark.acceptance

LOCAL = ZoneInfo("Europe/Chisinau")
NOW = datetime(2026, 6, 15, 9, 0, tzinfo=LOCAL)
LWD = datetime(2026, 6, 22, 18, 0, tzinfo=LOCAL)
EMPLOYEE = 6
SEEDED_EMPLOYEE = 9
MANAGER = 4
DIRECTOR = 1
ACCOUNTANT = 12
ADMIN = 3
CALENDARS = {2026: load_holiday_calendar(2026)}


def _hash(seed: str) -> str:
    import hashlib

    return hashlib.sha256(seed.encode("utf-8")).hexdigest()


def _set_six_unused_days(seeded: MigratedDb) -> None:
    with seeded.engine.begin() as connection:
        connection.execute(
            text(
                "UPDATE leave_balances SET entitlement_days = 10, used_days = 4, pending_days = 0 "
                "WHERE employee_id = (SELECT id FROM employees WHERE person_id = "
                "(SELECT person_id FROM users WHERE id = :user)) "
                "AND absence_type_id = (SELECT id FROM absence_types WHERE code = 'annual')"
            ),
            {"user": user_id(EMPLOYEE)},
        )


def _submit_resignation(
    seeded: MigratedDb, *, index: int = EMPLOYEE, on: date = date(2026, 6, 15)
) -> dict[str, object]:
    factory = SqlUnitOfWorkFactory(seeded.engine)
    result = SubmitResignation(factory, clock=FixedClock(NOW)).execute(
        actor_user_id=user_id(index),
        resignation_date=on,
        ground="standard",
        reason="Relocation",
        requested_last_working_day=None,
        handover_note=None,
        locale="ru",
        calendars=CALENDARS,
        idempotency_key=f"ac05-resignation-{index}-0001",
        request_hash=_hash(f"ac05-resignation-{index}"),
        method="POST",
        path="/api/v1/me/resignation",
    )
    return dict(result.body)


def _case_id(seeded: MigratedDb, employee_index: int = EMPLOYEE) -> UUID:
    with seeded.engine.connect() as connection:
        return connection.execute(
            text(
                "SELECT c.id FROM offboarding_cases c JOIN employees e ON e.id = c.employee_id "
                "WHERE e.person_id = (SELECT person_id FROM users WHERE id = :user) "
                "ORDER BY c.created_at DESC LIMIT 1"
            ),
            {"user": user_id(employee_index)},
        ).scalar_one()


def _complete(
    seeded: MigratedDb,
    *,
    case_id: UUID,
    task_type: str,
    actor_index: int,
    clock: datetime = NOW,
    key: str,
) -> dict[str, object]:
    factory = SqlUnitOfWorkFactory(seeded.engine)
    with factory() as uow:
        case = uow.offboarding.get(case_id)
        assert case is not None
        task = next(task for task in case.tasks if task.task_type.value == task_type)
        expected = task.version
    result = CompleteOffboardingTask(factory, clock=FixedClock(clock)).execute(
        actor_user_id=user_id(actor_index),
        case_id=case_id,
        task_id=task.id,
        evidence_kind="note",
        evidence_note="done",
        evidence_document_id=None,
        expected_version=expected,
        idempotency_key=key,
        request_hash=_hash(key),
        method="POST",
        path=f"/api/v1/hr/offboarding/{case_id}/tasks/{task.id}/complete",
    )
    return dict(result.body)


def _seed_pending_request_and_token(seeded: MigratedDb, employee_index: int) -> UUID:
    with seeded.engine.connect() as connection:
        employee_id = connection.execute(
            text(
                "SELECT id FROM employees WHERE person_id = "
                "(SELECT person_id FROM users WHERE id = :user)"
            ),
            {"user": user_id(employee_index)},
        ).scalar_one()
    request_id = uuid4()
    with seeded.engine.begin() as connection:
        token_id = uuid4()
        connection.execute(
            text(
                "INSERT INTO agent_tokens (id, organization_id, user_id, name, token_prefix, "
                "token_hash, scopes, status, expires_at, created_at, updated_at) "
                "SELECT :id, organization_id, :user, 'demo', :prefix, :hash, "
                "ARRAY['employee'], 'active', '2026-12-01T00:00:00Z', "
                "'2026-06-01T00:00:00Z', '2026-06-01T00:00:00Z' "
                "FROM users WHERE id = :user"
            ),
            {
                "id": token_id,
                "user": user_id(employee_index),
                "prefix": f"sl_agent_{token_id}",
                "hash": "b" * 64,
            },
        )
        connection.execute(
            text(
                "INSERT INTO requests (id, organization_id, request_no, request_type, "
                "absence_type_id, subject_employee_id, requested_by_user_id, created_by_user_id, "
                "org_unit_id, starts_on, ends_on, unit, days_count, status, "
                "current_approver_user_id, submitted_at, created_at, updated_at) "
                "SELECT :id, organization_id, 'REQ-2026-0998', 'absence', "
                "(SELECT id FROM absence_types WHERE code = 'annual'), :employee, :user, :user, "
                "org_unit_id, '2026-07-01', '2026-07-02', 'calendar_days', 2, 'pending_manager', "
                ":manager, '2026-06-10T09:00:00Z', '2026-06-10T09:00:00Z', "
                "'2026-06-10T09:00:00Z' FROM employees WHERE id = :employee"
            ),
            {
                "id": request_id,
                "employee": employee_id,
                "user": user_id(employee_index),
                "manager": user_id(MANAGER),
            },
        )
        connection.execute(
            text(
                "UPDATE leave_balances SET pending_days = 2 WHERE employee_id = :employee "
                "AND absence_type_id = (SELECT id FROM absence_types WHERE code = 'annual')"
            ),
            {"employee": employee_id},
        )
    return request_id


def test_ac05_resignation_creates_case_notice_and_compensation(seeded: MigratedDb) -> None:
    _set_six_unused_days(seeded)

    body = _submit_resignation(seeded)

    case = body["offboarding_case"]
    assert isinstance(case, dict)
    assert case["trigger"] == "resignation"
    assert case["status"] == "notice_running"
    assert body["notice"]["notice_days"] == 14
    assert body["notice"]["last_working_day"] == "2026-06-29"
    assert body["compensation"]["unused_leave_days"] == 6.0
    task_types = {task["task_type"] for task in case["checklist"]}
    assert task_types == {
        "handover",
        "access_revocation",
        "exit_interview",
        "payroll",
        "asset_return",
        "other",
    }
    with seeded.engine.connect() as connection:
        employee = connection.execute(
            text(
                "SELECT status FROM employees WHERE person_id = "
                "(SELECT person_id FROM users WHERE id = :user)"
            ),
            {"user": user_id(EMPLOYEE)},
        ).scalar_one()
    assert employee == "leaving"


def test_ac05_access_is_revoked_and_requests_cancelled_on_the_last_working_day(
    seeded: MigratedDb,
) -> None:
    case_id = _case_id(seeded, SEEDED_EMPLOYEE)
    _complete(
        seeded,
        case_id=case_id,
        task_type="access_revocation",
        actor_index=DIRECTOR,
        key="ac05-access-0001",
    )
    _complete(
        seeded,
        case_id=case_id,
        task_type="handover",
        actor_index=MANAGER,
        key="ac05-handover-0001",
    )
    _complete(
        seeded,
        case_id=case_id,
        task_type="exit_interview",
        actor_index=DIRECTOR,
        key="ac05-exit-0001",
    )
    _complete(
        seeded,
        case_id=case_id,
        task_type="payroll",
        actor_index=ACCOUNTANT,
        key="ac05-payroll-0001",
    )
    _complete(
        seeded,
        case_id=case_id,
        task_type="asset_return",
        actor_index=ADMIN,
        key="ac05-asset-0001",
    )
    request_id = _seed_pending_request_and_token(seeded, SEEDED_EMPLOYEE)

    report = ProcessOffboarding(
        SqlUnitOfWorkFactory(seeded.engine), clock=FixedClock(LWD)
    ).execute()
    assert report["terminated"] == 1
    assert report["requests_cancelled"] == 1
    assert report["users_disabled"] == 1
    assert report["tokens_revoked"] == 1

    with seeded.engine.connect() as connection:
        case = connection.execute(
            text("SELECT status FROM offboarding_cases WHERE id = :id"), {"id": case_id}
        ).scalar_one()
        user = connection.execute(
            text("SELECT status FROM users WHERE id = :id"), {"id": user_id(SEEDED_EMPLOYEE)}
        ).scalar_one()
        employee = connection.execute(
            text(
                "SELECT status FROM employees WHERE person_id = "
                "(SELECT person_id FROM users WHERE id = :user)"
            ),
            {"user": user_id(SEEDED_EMPLOYEE)},
        ).scalar_one()
        request = connection.execute(
            text("SELECT status FROM requests WHERE id = :id"), {"id": request_id}
        ).scalar_one()
        token = connection.execute(
            text("SELECT status FROM agent_tokens WHERE user_id = :id"),
            {"id": user_id(SEEDED_EMPLOYEE)},
        ).scalar_one()
    assert case == "terminated"
    assert user == "disabled"
    assert employee == "terminated"
    assert request == "cancelled"
    assert token == "revoked"


def test_ac05_archive_turns_the_employee_into_an_alumnus(seeded: MigratedDb) -> None:
    case_id = _case_id(seeded, SEEDED_EMPLOYEE)
    for task_type, actor, key in (
        ("access_revocation", DIRECTOR, "ac05-arch-access-0001"),
        ("handover", MANAGER, "ac05-arch-handover-0001"),
        ("exit_interview", DIRECTOR, "ac05-arch-exit-0001"),
        ("payroll", ACCOUNTANT, "ac05-arch-payroll-0001"),
        ("asset_return", ADMIN, "ac05-arch-asset-0001"),
    ):
        _complete(seeded, case_id=case_id, task_type=task_type, actor_index=actor, key=key)
    factory = SqlUnitOfWorkFactory(seeded.engine)
    ProcessOffboarding(factory, clock=FixedClock(LWD)).execute()
    report = ProcessOffboarding(factory, clock=FixedClock(LWD)).execute()
    assert report["archived"] == 1

    with seeded.engine.connect() as connection:
        case = connection.execute(
            text("SELECT status FROM offboarding_cases WHERE id = :id"), {"id": case_id}
        ).scalar_one()
        employee = connection.execute(
            text(
                "SELECT status FROM employees WHERE person_id = "
                "(SELECT person_id FROM users WHERE id = :user)"
            ),
            {"user": user_id(SEEDED_EMPLOYEE)},
        ).scalar_one()
    assert case == "archived"
    assert employee == "alumni"


def test_ac05_withdrawal_inside_seven_days_cancels_the_case(seeded: MigratedDb) -> None:
    _submit_resignation(seeded)

    body = WithdrawResignation(
        SqlUnitOfWorkFactory(seeded.engine),
        clock=FixedClock(datetime(2026, 6, 20, 10, 0, tzinfo=LOCAL)),
    ).execute(actor_user_id=user_id(EMPLOYEE), on_date=date(2026, 6, 20))

    assert body["offboarding_case"]["status"] == "cancelled"
    assert body["employee_status"] == "active"
    with seeded.engine.connect() as connection:
        audit = connection.execute(
            text(
                "SELECT action FROM audit_logs WHERE action = 'offboarding.withdraw' "
                "ORDER BY chain_seq DESC LIMIT 1"
            )
        ).scalar_one()
    assert audit == "offboarding.withdraw"


def test_ac05_probation_failure_has_no_notice_and_is_audited(seeded: MigratedDb) -> None:
    _set_six_unused_days(seeded)
    with seeded.engine.connect() as connection:
        employee_id = connection.execute(
            text(
                "SELECT id FROM employees WHERE person_id = "
                "(SELECT person_id FROM users WHERE id = :user)"
            ),
            {"user": user_id(EMPLOYEE)},
        ).scalar_one()
    factory = SqlUnitOfWorkFactory(seeded.engine)
    result = InitiateSeparation(factory, clock=FixedClock(NOW)).execute(
        actor_user_id=user_id(DIRECTOR),
        employee_id=employee_id,
        reason=OffboardingReason.PROBATION_FAIL,
        effective_date=date(2026, 6, 18),
        calendars=CALENDARS,
        idempotency_key="ac05-probation-0001",
        request_hash=_hash("ac05-probation"),
        method="POST",
        path="/internal/offboarding/probation-fail",
    )
    body = dict(result.body)
    case = body["offboarding_case"]
    assert isinstance(case, dict)
    assert case["status"] == "terminated"
    assert case["notice"]["notice_days"] == 0
    assert case["compensation"]["unused_leave_days"] == 6.0
    assert body["employee_status"] == "terminated"
    with seeded.engine.connect() as connection:
        audit = connection.execute(
            text(
                "SELECT action, delegation_id, on_behalf_of_user_id FROM audit_logs "
                "WHERE action = 'offboarding.order' ORDER BY chain_seq DESC LIMIT 1"
            )
        ).one()
        user = connection.execute(
            text("SELECT status FROM users WHERE id = :id"), {"id": user_id(EMPLOYEE)}
        ).scalar_one()
    assert audit.action == "offboarding.order"
    assert audit.delegation_id is not None
    assert audit.on_behalf_of_user_id == user_id(2)
    assert user == "disabled"


def test_ac05_head_of_unit_gets_one_month_notice(seeded: MigratedDb) -> None:
    body = _submit_resignation(seeded, index=MANAGER)

    assert body["notice"]["notice_rule"] == "NR-RESIGNATION-HEAD"
    assert body["notice"]["last_working_day"] == "2026-07-15"
    assert body["notice"]["notice_days"] == 30


def test_ac05_employee_status_is_terminated_without_auto_termination(seeded: MigratedDb) -> None:
    body = _submit_resignation(seeded)
    case = body["offboarding_case"]
    assert isinstance(case, dict)
    # The submission alone never terminates the employee; date X is a scheduled action.
    assert case["status"] == "notice_running"
    with seeded.engine.connect() as connection:
        employee = connection.execute(
            text(
                "SELECT status FROM employees WHERE person_id = "
                "(SELECT person_id FROM users WHERE id = :user)"
            ),
            {"user": user_id(EMPLOYEE)},
        ).scalar_one()
    assert employee == "leaving"


def test_ac05_settlement_days_are_not_money(seeded: MigratedDb) -> None:
    _set_six_unused_days(seeded)
    body = _submit_resignation(seeded)
    compensation = body["compensation"]
    assert isinstance(compensation, dict)
    assert compensation["unused_leave_days"] == 6.0
    assert compensation["amount"] == {"amount": "0.00", "currency": "MDL"}
    assert Decimal(str(compensation["unused_leave_days"])) == Decimal("6")


def test_ac05_hr_cannot_separate_themselves(seeded: MigratedDb) -> None:
    from staffloop.application.ports.identity import ApplicationError

    factory = SqlUnitOfWorkFactory(seeded.engine)
    with seeded.engine.connect() as connection:
        director_employee_id = connection.execute(
            text(
                "SELECT id FROM employees WHERE person_id = "
                "(SELECT person_id FROM users WHERE id = :user)"
            ),
            {"user": user_id(DIRECTOR)},
        ).scalar_one()
    with pytest.raises(ApplicationError) as error:
        InitiateSeparation(factory, clock=FixedClock(NOW)).execute(
            actor_user_id=user_id(DIRECTOR),
            employee_id=director_employee_id,
            reason=OffboardingReason.PROBATION_FAIL,
            effective_date=date(2026, 6, 18),
            calendars=CALENDARS,
            idempotency_key="ac05-sod-0001",
            request_hash=_hash("ac05-sod"),
            method="POST",
            path="/internal/offboarding/probation-fail",
        )
    assert error.value.code == "sod_self_approval"


@pytest.mark.parametrize(
    "reason",
    [OffboardingReason.MUTUAL_AGREEMENT, OffboardingReason.FIXED_TERM_END],
)
def test_ac05_mutual_and_fixed_term_open_a_zero_notice_case(
    seeded: MigratedDb, reason: OffboardingReason
) -> None:
    with seeded.engine.connect() as connection:
        employee_7 = connection.execute(
            text(
                "SELECT id FROM employees WHERE person_id = "
                "(SELECT person_id FROM users WHERE id = :user)"
            ),
            {"user": user_id(7)},
        ).scalar_one()
    result = InitiateSeparation(SqlUnitOfWorkFactory(seeded.engine), clock=FixedClock(NOW)).execute(
        actor_user_id=user_id(DIRECTOR),
        employee_id=employee_7,
        reason=reason,
        effective_date=date(2026, 6, 30),
        calendars=CALENDARS,
        idempotency_key=f"ac05-agreement-{reason.value}-0001",
        request_hash=_hash(f"ac05-agreement-{reason.value}"),
        method="POST",
        path=f"/internal/offboarding/{reason.value}",
    )
    body = dict(result.body)
    case = body["offboarding_case"]
    assert isinstance(case, dict)
    assert case["trigger"] == (
        "mutual" if reason is OffboardingReason.MUTUAL_AGREEMENT else "fixed_term_end"
    )
    assert case["status"] == "notice_running"
    assert case["notice"]["notice_days"] == 0
    assert case["last_working_day"] == "2026-06-30"
    assert body["employee_status"] == "leaving"
