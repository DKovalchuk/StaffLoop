"""Offboarding API, date-X processing and idempotency (T09)."""

from __future__ import annotations

from datetime import date, datetime
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from staffloop.application.offboarding import ProcessOffboarding, WithdrawResignation
from staffloop.bootstrap.app import create_app
from staffloop.bootstrap.seed import seed_all
from staffloop.bootstrap.seed.personas import user_id
from staffloop.bootstrap.settings import Settings
from staffloop.core.clock import FixedClock
from staffloop.infrastructure.db.uow import SqlUnitOfWorkFactory
from tests.integration.support import MigratedDb

pytestmark = [pytest.mark.integration, pytest.mark.acceptance]

LOCAL = ZoneInfo("Europe/Chisinau")
DEMO = datetime(2026, 6, 15, 9, 0, tzinfo=LOCAL)
LWD = datetime(2026, 6, 22, 18, 0, tzinfo=LOCAL)
EMPLOYEE = 6
MANAGER = 4
DIRECTOR = 1
HR = 2
ACCOUNTANT = 12
EMPLOYEE_9 = 9


@pytest.fixture
def seeded(migrated_db: MigratedDb) -> MigratedDb:
    seed_all(migrated_db.engine)
    return migrated_db


def client_for(seeded: MigratedDb, *, now: datetime = DEMO) -> TestClient:
    settings = Settings(
        _env_file=None,
        app_env="test",
        secret_key="test-secret-key",
        database_url=seeded.engine.url.render_as_string(hide_password=False),
        demo_mode=True,
        offline=True,
    )
    app = create_app(settings)
    app.state.clock = FixedClock(now)
    return TestClient(app)


def login(client: TestClient, index: int) -> str:
    response = client.post(
        "/api/v1/auth/login", json={"mode": "demo", "user_id": str(user_id(index))}
    )
    assert response.status_code == 200, response.text
    return response.json()["csrf_token"]


def headers(csrf: str, key: str) -> dict[str, str]:
    return {"X-CSRF-Token": csrf, "Idempotency-Key": key}


def count(engine: object, table: str, where: str = "true") -> int:
    with engine.connect() as connection:  # type: ignore[attr-defined]
        return int(
            connection.execute(text(f"SELECT count(*) FROM {table} WHERE {where}")).scalar_one()
        )


def row(engine: object, sql: str, **params: object) -> object:
    with engine.connect() as connection:  # type: ignore[attr-defined]
        return connection.execute(text(sql), params).one()


def test_resignation_creates_case_notice_compensation_and_checklist(seeded: MigratedDb) -> None:
    before = {
        "cases": count(seeded.engine, "offboarding_cases"),
        "tasks": count(seeded.engine, "lifecycle_tasks"),
        "requests": count(seeded.engine, "requests"),
        "events": count(seeded.engine, "events"),
        "audit": count(seeded.engine, "audit_logs"),
    }
    with client_for(seeded) as client:
        csrf = login(client, EMPLOYEE)
        response = client.post(
            "/api/v1/me/resignation",
            json={"resignation_date": "2026-06-15", "ground": "standard", "reason": "Relocation"},
            headers=headers(csrf, "resignation-int-0001"),
        )
        assert response.status_code == 201, response.text
        body = response.json()

        replay = client.post(
            "/api/v1/me/resignation",
            json={"resignation_date": "2026-06-15", "ground": "standard", "reason": "Relocation"},
            headers=headers(csrf, "resignation-int-0001"),
        )
        assert replay.status_code == 201
        assert replay.headers["Idempotency-Replayed"] == "true"
        assert replay.json() == body

        conflict = client.post(
            "/api/v1/me/resignation",
            json={"resignation_date": "2026-06-15", "ground": "standard"},
            headers=headers(csrf, "resignation-int-0002"),
        )
        assert conflict.status_code == 409
        assert conflict.json()["code"] == "offboarding_exists"

    assert body["request"]["request_type"] == "resignation"
    assert body["offboarding_case"]["status"] == "notice_running"
    assert body["offboarding_case"]["trigger"] == "resignation"
    assert body["notice"]["notice_days"] == 14
    assert body["notice"]["last_working_day"] == "2026-06-29"
    assert body["compensation"]["unused_leave_days"] >= 0
    assert len(body["offboarding_case"]["checklist"]) == 6
    assert body["pending_requests"] == 0

    assert count(seeded.engine, "offboarding_cases") == before["cases"] + 1
    assert count(seeded.engine, "lifecycle_tasks") == before["tasks"] + 6
    assert count(seeded.engine, "requests") == before["requests"] + 1
    assert count(seeded.engine, "events") > before["events"]
    assert count(seeded.engine, "audit_logs") > before["audit"]
    case = row(
        seeded.engine,
        "SELECT status, notice_days, last_working_day, withdrawal_deadline, unused_leave_days "
        "FROM offboarding_cases WHERE employee_id = (SELECT id FROM employees WHERE "
        "person_id = (SELECT person_id FROM users WHERE id = :user))",
        user=user_id(EMPLOYEE),
    )
    assert case.status == "notice_running"
    assert case.notice_days == 14
    assert case.last_working_day == date(2026, 6, 29)
    assert case.withdrawal_deadline == date(2026, 6, 22)
    assert case.unused_leave_days is not None
    employee_status = row(
        seeded.engine,
        "SELECT status FROM employees WHERE person_id = (SELECT person_id FROM users WHERE id = :user)",
        user=user_id(EMPLOYEE),
    )
    assert employee_status.status == "leaving"
    audit = row(
        seeded.engine,
        "SELECT actor_user_id, action FROM audit_logs WHERE action = 'offboarding.initiate' "
        "ORDER BY chain_seq DESC LIMIT 1",
    )
    assert audit.action == "offboarding.initiate"
    assert audit.actor_user_id == user_id(EMPLOYEE)


def test_head_of_unit_gets_one_calendar_month_notice(seeded: MigratedDb) -> None:
    with client_for(seeded) as client:
        csrf = login(client, MANAGER)
        response = client.post(
            "/api/v1/me/resignation",
            json={"resignation_date": "2026-06-15", "ground": "standard"},
            headers=headers(csrf, "resignation-head-0001"),
        )
    assert response.status_code == 201, response.text
    notice = response.json()["notice"]
    assert notice["notice_rule"] == "NR-RESIGNATION-HEAD"
    assert notice["last_working_day"] == "2026-07-15"
    assert notice["notice_days"] == 30


def test_art_85_2_without_reduced_terms_is_refused(seeded: MigratedDb) -> None:
    with client_for(seeded) as client:
        csrf = login(client, EMPLOYEE)
        response = client.post(
            "/api/v1/me/resignation",
            json={"resignation_date": "2026-06-15", "ground": "art_85_2"},
            headers=headers(csrf, "resignation-art-0001"),
        )
    assert response.status_code == 422
    assert response.json()["code"] == "notice_rule_missing"


def test_hr_offboarding_list_requires_hr_scope(seeded: MigratedDb) -> None:
    with client_for(seeded) as client:
        employee_csrf = login(client, EMPLOYEE)
        denied = client.get("/api/v1/hr/offboarding", headers={"X-CSRF-Token": employee_csrf})
        assert denied.status_code == 403

        director_csrf = login(client, DIRECTOR)
        allowed = client.get("/api/v1/hr/offboarding", headers={"X-CSRF-Token": director_csrf})
        assert allowed.status_code == 200, allowed.text
        body = allowed.json()
        assert body["meta"]["total"] >= 1
        assert body["items"][0]["status"] == "notice_running"
        assert body["items"][0]["pending_requests"] == 0

        filtered = client.get(
            "/api/v1/hr/offboarding?status=archived",
            headers={"X-CSRF-Token": director_csrf},
        )
        assert filtered.status_code == 200
        assert filtered.json()["items"] == []


def test_disabled_hr_cannot_log_in(seeded: MigratedDb) -> None:
    with client_for(seeded) as client:
        response = client.post(
            "/api/v1/auth/login", json={"mode": "demo", "user_id": str(user_id(HR))}
        )
    assert response.status_code == 403
    assert response.json()["code"] == "user_disabled"


def test_task_completion_is_owner_only_and_advances_the_case(seeded: MigratedDb) -> None:
    case = row(
        seeded.engine,
        "SELECT id FROM offboarding_cases WHERE case_no = 'OFF-2026-001'",
    )
    tasks = _task_map(seeded)
    with client_for(seeded) as client:
        manager_csrf = login(client, MANAGER)
        denied = client.post(
            f"/api/v1/hr/offboarding/{case.id}/tasks/{tasks['access_revocation']['id']}/complete",
            json={
                "evidence": {"kind": "note", "note": "should be denied"},
                "expected_version": tasks["access_revocation"]["version"],
            },
            headers=headers(manager_csrf, "task-denied-0001"),
        )
        assert denied.status_code == 403
        assert denied.json()["code"] == "task_not_assigned"

        director_csrf = login(client, DIRECTOR)
        completed = client.post(
            f"/api/v1/hr/offboarding/{case.id}/tasks/{tasks['access_revocation']['id']}/complete",
            json={
                "evidence": {"kind": "note", "note": "Mailbox and dossier access removed"},
                "expected_version": tasks["access_revocation"]["version"],
            },
            headers=headers(director_csrf, "task-access-0001"),
        )
        assert completed.status_code == 200, completed.text
        body = completed.json()
        assert body["task"]["status"] == "done"
        assert body["offboarding_case"]["status"] == "handover"
        assert body["remaining_tasks"] == 4
        assert body["state_transition"] == {
            "from": "notice_running",
            "to": "handover",
            "trigger": "hr_offboarding_task_complete",
        }

        stale = client.post(
            f"/api/v1/hr/offboarding/{case.id}/tasks/{tasks['access_revocation']['id']}/complete",
            json={
                "evidence": {"kind": "note", "note": "again"},
                "expected_version": tasks["access_revocation"]["version"],
            },
            headers=headers(director_csrf, "task-access-0002"),
        )
        assert stale.status_code == 409
        assert stale.json()["code"] in {"task_already_done", "version_mismatch"}


def _complete(seeded: MigratedDb, index: int, task: dict[str, object], key: str) -> None:
    with client_for(seeded) as client:
        csrf = login(client, index)
        response = client.post(
            f"/api/v1/hr/offboarding/{task['case_id']}/tasks/{task['id']}/complete",
            json={
                "evidence": {"kind": "note", "note": "done"},
                "expected_version": task["version"],
            },
            headers=headers(csrf, key),
        )
        assert response.status_code == 200, response.text


def _task_map(seeded: MigratedDb) -> dict[str, dict[str, object]]:
    with client_for(seeded) as client:
        csrf = login(client, DIRECTOR)
        cases = client.get(
            "/api/v1/hr/offboarding",
            headers={"X-CSRF-Token": csrf},
        ).json()["items"]
    case = next(item for item in cases if item["id"] != "")
    return {task["task_type"]: {**task, "case_id": case["id"]} for task in case["checklist"]}


def test_date_x_revokes_access_cancels_pending_requests_and_archives(
    seeded: MigratedDb,
) -> None:
    tasks = _task_map(seeded)
    _complete(seeded, DIRECTOR, tasks["access_revocation"], "seed-access-0001")
    _complete(seeded, MANAGER, tasks["handover"], "seed-handover-0001")
    _complete(seeded, DIRECTOR, tasks["exit_interview"], "seed-exit-0001")
    _complete(seeded, ACCOUNTANT, tasks["payroll"], "seed-payroll-0001")
    _complete(seeded, 3, tasks["asset_return"], "seed-asset-0001")

    # One pending leave request and one active agent token at date X.
    token_id = uuid4()
    with seeded.engine.begin() as connection:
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
                "user": user_id(EMPLOYEE_9),
                "prefix": f"sl_agent_{token_id}",
                "hash": "a" * 64,
            },
        )
        connection.execute(
            text(
                "INSERT INTO requests (id, organization_id, request_no, request_type, "
                "absence_type_id, subject_employee_id, requested_by_user_id, created_by_user_id, "
                "org_unit_id, starts_on, ends_on, unit, days_count, status, "
                "current_approver_user_id, submitted_at, created_at, updated_at) "
                "SELECT :id, organization_id, 'REQ-2026-0999', 'absence', "
                "(SELECT id FROM absence_types WHERE code = 'annual'), :employee, :user, :user, "
                "org_unit_id, '2026-07-01', '2026-07-02', 'calendar_days', 2, 'pending_manager', "
                ":manager, '2026-06-10T09:00:00Z', '2026-06-10T09:00:00Z', "
                "'2026-06-10T09:00:00Z' FROM employees WHERE id = :employee"
            ),
            {
                "id": uuid4(),
                "employee": row(
                    seeded.engine,
                    "SELECT id FROM employees WHERE person_id = "
                    "(SELECT person_id FROM users WHERE id = :user)",
                    user=user_id(EMPLOYEE_9),
                ).id,
                "user": user_id(EMPLOYEE_9),
                "manager": user_id(MANAGER),
            },
        )
        connection.execute(
            text(
                "UPDATE leave_balances SET pending_days = 2 WHERE employee_id = "
                "(SELECT id FROM employees WHERE person_id = "
                "(SELECT person_id FROM users WHERE id = :user)) "
                "AND absence_type_id = (SELECT id FROM absence_types WHERE code = 'annual')"
            ),
            {"user": user_id(EMPLOYEE_9)},
        )

    factory = SqlUnitOfWorkFactory(seeded.engine)
    report = ProcessOffboarding(factory, clock=FixedClock(LWD)).execute()
    assert report["terminated"] == 1
    assert report["requests_cancelled"] == 1
    assert report["users_disabled"] == 1
    assert report["tokens_revoked"] == 1

    case = row(
        seeded.engine,
        "SELECT status, terminated_at FROM offboarding_cases WHERE case_no = 'OFF-2026-001'",
    )
    assert case.status == "terminated"
    assert case.terminated_at is not None
    user = row(seeded.engine, "SELECT status FROM users WHERE id = :user", user=user_id(EMPLOYEE_9))
    assert user.status == "disabled"
    employee = row(
        seeded.engine,
        "SELECT status, termination_date FROM employees WHERE person_id = "
        "(SELECT person_id FROM users WHERE id = :user)",
        user=user_id(EMPLOYEE_9),
    )
    assert employee.status == "terminated"
    assert employee.termination_date == date(2026, 6, 22)
    token = row(
        seeded.engine,
        "SELECT status, revoked_at FROM agent_tokens WHERE user_id = :user",
        user=user_id(EMPLOYEE_9),
    )
    assert token.status == "revoked"
    assert token.revoked_at is not None
    request = row(seeded.engine, "SELECT status FROM requests WHERE request_no = 'REQ-2026-0999'")
    assert request.status == "cancelled"
    balance = row(
        seeded.engine,
        "SELECT pending_days FROM leave_balances WHERE employee_id = "
        "(SELECT id FROM employees WHERE person_id = "
        "(SELECT person_id FROM users WHERE id = :user)) "
        "AND absence_type_id = (SELECT id FROM absence_types WHERE code = 'annual')",
        user=user_id(EMPLOYEE_9),
    )
    assert balance.pending_days == 0

    report = ProcessOffboarding(factory, clock=FixedClock(LWD)).execute()
    assert report["archived"] == 1
    case = row(
        seeded.engine,
        "SELECT status, archived_at FROM offboarding_cases WHERE case_no = 'OFF-2026-001'",
    )
    assert case.status == "archived"
    employee = row(
        seeded.engine,
        "SELECT status FROM employees WHERE person_id = "
        "(SELECT person_id FROM users WHERE id = :user)",
        user=user_id(EMPLOYEE_9),
    )
    assert employee.status == "alumni"


def test_withdrawal_inside_the_window_keeps_the_employee_active(seeded: MigratedDb) -> None:
    with client_for(seeded) as client:
        csrf = login(client, EMPLOYEE)
        response = client.post(
            "/api/v1/me/resignation",
            json={"resignation_date": "2026-06-15", "ground": "standard"},
            headers=headers(csrf, "resignation-withdraw-0001"),
        )
        assert response.status_code == 201, response.text
    factory = SqlUnitOfWorkFactory(seeded.engine)
    body = WithdrawResignation(
        factory, clock=FixedClock(datetime(2026, 6, 20, 10, 0, tzinfo=LOCAL))
    ).execute(
        actor_user_id=user_id(EMPLOYEE),
        on_date=date(2026, 6, 20),
    )
    assert body["offboarding_case"]["status"] == "cancelled"
    assert body["employee_status"] == "active"
    employee = row(
        seeded.engine,
        "SELECT status FROM employees WHERE person_id = (SELECT person_id FROM users WHERE id = :user)",
        user=user_id(EMPLOYEE),
    )
    assert employee.status == "active"


def test_withdrawal_after_the_deadline_is_refused(seeded: MigratedDb) -> None:
    with client_for(seeded) as client:
        csrf = login(client, EMPLOYEE)
        response = client.post(
            "/api/v1/me/resignation",
            json={"resignation_date": "2026-06-15", "ground": "standard"},
            headers=headers(csrf, "resignation-late-0001"),
        )
        assert response.status_code == 201, response.text
    factory = SqlUnitOfWorkFactory(seeded.engine)
    with pytest.raises(Exception) as error:
        WithdrawResignation(
            factory, clock=FixedClock(datetime(2026, 6, 23, 10, 0, tzinfo=LOCAL))
        ).execute(actor_user_id=user_id(EMPLOYEE), on_date=date(2026, 6, 23))
    assert getattr(error.value, "code", "") == "withdrawal_closed"
