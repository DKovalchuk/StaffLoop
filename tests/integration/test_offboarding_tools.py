"""Offboarding agent tool: get_offboarding_status."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from staffloop.bootstrap.app import create_app
from staffloop.bootstrap.seed import seed_all
from staffloop.bootstrap.seed.employment import employee_id
from staffloop.bootstrap.seed.personas import ORG_ID, user_id
from staffloop.bootstrap.settings import Settings
from staffloop.core.clock import FixedClock
from staffloop.domain.administration.assignment import AssignmentScope, UserRoleAssignment
from staffloop.domain.administration.role import Role, RoleScopeKind
from staffloop.infrastructure.db.repositories.administration import (
    SqlRoleRepository,
    SqlUserRoleAssignmentRepository,
)
from tests.integration.support import MigratedDb

pytestmark = pytest.mark.integration

LOCAL = ZoneInfo("Europe/Chisinau")
DEMO = datetime(2026, 6, 15, 9, 0, tzinfo=LOCAL)
DEMO_UTC = datetime(2026, 6, 15, 6, 0, tzinfo=UTC)
OWNER = 14
DIRECTOR = 1
MANAGER = 4
EMPLOYEE = 6
LEAVING = 9
ACCOUNTANT = 12
FINANCE_MANAGER = 11
CASE_ID = UUID("1d000000-0000-4000-8000-000000000001")
HANDOVER_TASK = UUID("1e000000-0000-4000-8000-000000000001")
ACCESS_TASK = UUID("1e000000-0000-4000-8000-000000000002")
PAYROLL_TASK = UUID("1e000000-0000-4000-8000-000000000004")
MATERNITY_DOCUMENT_ID = UUID("1f000000-0000-4000-8000-000000000001")
ADMIN_ROLE_ID = UUID("2c000000-0000-4000-8000-0000000000f1")


@pytest.fixture
def seeded(migrated_db: MigratedDb) -> MigratedDb:
    seed_all(migrated_db.engine)
    return migrated_db


def grant_agent_administrator(engine: object) -> None:
    with Session(engine) as session, session.begin():  # type: ignore[arg-type]
        SqlRoleRepository(session).add(
            Role.create(
                role_id=ADMIN_ROLE_ID,
                organization_id=ORG_ID,
                code="agent_admin",
                scope_kind=RoleScopeKind.COMPANY,
                rank=90,
                is_system=False,
                permission_codes=frozenset({"admin.agent_token.manage"}),
            )
        )
        SqlUserRoleAssignmentRepository(session).add(
            UserRoleAssignment.grant(
                assignment_id=uuid4(),
                user_id=user_id(OWNER),
                role_id=ADMIN_ROLE_ID,
                scope_type=AssignmentScope.COMPANY,
                valid_from=DEMO_UTC - timedelta(days=1),
                reason="offboarding tool test administrator",
            )
        )


def agent_client(seeded: MigratedDb) -> TestClient:
    settings = Settings(
        _env_file=None,
        app_env="test",
        secret_key="test-secret-key",
        database_url=seeded.engine.url.render_as_string(hide_password=False),
        demo_mode=True,
        offline=True,
    )
    app = create_app(settings)
    app.state.clock = FixedClock(DEMO)
    return TestClient(app)


def login(client: TestClient, index: int) -> str:
    response = client.post(
        "/api/v1/auth/login", json={"mode": "demo", "user_id": str(user_id(index))}
    )
    assert response.status_code == 200, response.text
    return response.json()["csrf_token"]


def issue_token(
    client: TestClient, csrf: str, *, user: int, scopes: list[str], key: str
) -> dict[str, Any]:
    response = client.post(
        "/api/v1/admin/agent-tokens",
        json={
            "user_id": str(user_id(user)),
            "name": f"offboarding-{user}",
            "scopes": scopes,
            "ttl_hours": 8,
        },
        headers={"X-CSRF-Token": csrf, "Idempotency-Key": key},
    )
    assert response.status_code == 201, response.text
    return response.json()


def call_tool(
    client: TestClient,
    raw_token: str,
    tool: str,
    arguments: dict[str, Any],
    *,
    dry_run: bool,
    key: str | None = None,
    correlation: UUID | None = None,
    preview: dict[str, Any] | None = None,
) -> Any:
    headers = {"Authorization": f"Bearer {raw_token}"}
    if key is not None:
        headers["Idempotency-Key"] = key
    if correlation is not None:
        headers["X-Correlation-ID"] = str(correlation)
    body: dict[str, Any] = {"arguments": arguments, "dry_run": dry_run}
    if preview is not None:
        body["confirm_token"] = preview["confirm_token"]
        body["preview_hash"] = preview["preview_hash"]
    return client.post(f"/api/v1/agent/tools/{tool}", json=body, headers=headers)


def count(engine: object, table: str) -> int:
    with engine.connect() as connection:  # type: ignore[attr-defined]
        return int(connection.execute(text(f"SELECT count(*) FROM {table}")).scalar_one())


def scalar(engine: object, sql: str, **params: object) -> object:
    with engine.connect() as connection:  # type: ignore[attr-defined]
        return connection.execute(text(sql), params).scalar_one()


def test_initiate_resignation_previews_confirms_replays_and_audits(
    seeded: MigratedDb,
) -> None:
    grant_agent_administrator(seeded.engine)
    correlation = uuid4()
    with agent_client(seeded) as client:
        owner_csrf = login(client, OWNER)
        token = issue_token(
            client,
            owner_csrf,
            user=EMPLOYEE,
            scopes=["employee"],
            key="offboarding-resignation-token",
        )
        raw = str(token["token"])
        token_id = UUID(str(token["token_view"]["id"]))
        with seeded.engine.begin() as connection:
            connection.execute(
                text(
                    "INSERT INTO requests (id, organization_id, request_no, request_type, "
                    "absence_type_id, subject_employee_id, requested_by_user_id, "
                    "created_by_user_id, org_unit_id, starts_on, ends_on, unit, days_count, "
                    "status, current_approver_user_id, submitted_at, created_at, updated_at) "
                    "SELECT :id, organization_id, 'REQ-2026-0888', 'absence', "
                    "(SELECT id FROM absence_types WHERE code = 'annual'), e.id, :user, :user, "
                    "e.org_unit_id, '2026-08-17', '2026-08-18', 'calendar_days', 2, "
                    "'pending_manager', :manager, '2026-06-10T09:00:00Z', "
                    "'2026-06-10T09:00:00Z', '2026-06-10T09:00:00Z' "
                    "FROM employees e WHERE e.person_id = "
                    "(SELECT person_id FROM users WHERE id = :user)"
                ),
                {"id": uuid4(), "user": user_id(EMPLOYEE), "manager": user_id(MANAGER)},
            )
        arguments = {
            "resignation_date": "2026-06-15",
            "ground": "standard",
            "reason": "Relocation",
        }
        before = {
            "cases": count(seeded.engine, "offboarding_cases"),
            "tasks": count(seeded.engine, "lifecycle_tasks"),
            "requests": count(seeded.engine, "requests"),
        }

        preview_response = call_tool(
            client,
            raw,
            "initiate_resignation",
            arguments,
            dry_run=True,
            correlation=correlation,
        )
        assert preview_response.status_code == 200, preview_response.text
        preview = preview_response.json()
        assert preview["status"] == "preview"
        body = preview["preview"]
        assert body["notice"]["notice_days"] == 14
        assert body["last_working_day"] == "2026-06-29"
        assert body["access_revocation_date"] == "2026-06-29"
        assert len(body["checklist_preview"]) == 6
        assert body["pending_requests"] == 1
        assert count(seeded.engine, "offboarding_cases") == before["cases"]
        assert count(seeded.engine, "lifecycle_tasks") == before["tasks"]
        assert count(seeded.engine, "requests") == before["requests"]

        confirmed = call_tool(
            client,
            raw,
            "initiate_resignation",
            arguments,
            dry_run=False,
            key="offboarding-resignation-confirm-0001",
            preview=preview,
        )
        assert confirmed.status_code == 200, confirmed.text
        applied = confirmed.json()
        assert applied["status"] == "applied"
        assert applied["idempotency"]["replayed"] is False
        result = applied["result"]
        assert result["status"] == "initiated"
        assert len(result["task_ids"]) == 6
        assert result["last_working_day"] == "2026-06-29"
        assert result["pending_requests"] == 1
        assert count(seeded.engine, "offboarding_cases") == before["cases"] + 1
        assert count(seeded.engine, "lifecycle_tasks") == before["tasks"] + 6
        assert count(seeded.engine, "requests") == before["requests"] + 1
        employee_status = scalar(
            seeded.engine,
            "SELECT status FROM employees WHERE person_id = "
            "(SELECT person_id FROM users WHERE id = :user)",
            user=user_id(EMPLOYEE),
        )
        assert employee_status == "leaving"

        replay = call_tool(
            client,
            raw,
            "initiate_resignation",
            arguments,
            dry_run=False,
            key="offboarding-resignation-confirm-0001",
            preview=preview,
        )
        assert replay.status_code == 200, replay.text
        assert replay.json()["idempotency"]["replayed"] is True
        assert replay.json()["result"]["offboarding_case_id"] == result["offboarding_case_id"]
        assert count(seeded.engine, "offboarding_cases") == before["cases"] + 1

    with seeded.engine.connect() as connection:
        rows = (
            connection.execute(
                text(
                    "SELECT actor_type, actor_user_id, on_behalf_of_user_id, correlation_id, "
                    "action, outcome, after_state FROM audit_logs "
                    "WHERE agent_token_id = :token AND action LIKE 'agent.initiate_resignation.%' "
                    "ORDER BY chain_seq"
                ),
                {"token": token_id},
            )
            .mappings()
            .all()
        )
    assert {row["action"] for row in rows} == {
        "agent.initiate_resignation.preview",
        "agent.initiate_resignation.confirm",
    }
    assert all(row["actor_type"] == "agent" for row in rows)
    assert all(row["on_behalf_of_user_id"] == user_id(EMPLOYEE) for row in rows)
    assert all(row["correlation_id"] == correlation for row in rows)
    assert all(row["after_state"]["tool"] == "initiate_resignation" for row in rows)
    assert all(UUID(row["after_state"]["agent_call_id"]) for row in rows)
    assert len(rows) == 3
    assert sum(1 for row in rows if row["after_state"].get("replayed") is True) == 1
    assert scalar(
        seeded.engine,
        "SELECT actor_user_id FROM audit_logs WHERE action = 'offboarding.initiate' "
        "ORDER BY chain_seq DESC LIMIT 1",
    ) == user_id(EMPLOYEE)


def test_initiate_resignation_is_self_only_and_needs_the_employee_scope(
    seeded: MigratedDb,
) -> None:
    grant_agent_administrator(seeded.engine)
    with agent_client(seeded) as client:
        owner_csrf = login(client, OWNER)
        manager = issue_token(
            client, owner_csrf, user=MANAGER, scopes=["employee"], key="offboarding-self-token"
        )
        foreign = call_tool(
            client,
            str(manager["token"]),
            "initiate_resignation",
            {
                "employee_id": str(employee_id(EMPLOYEE)),
                "resignation_date": "2026-06-15",
                "ground": "standard",
            },
            dry_run=True,
        )
        assert foreign.status_code == 403
        assert foreign.json()["code"] == "forbidden"

        candidate = issue_token(
            client,
            owner_csrf,
            user=MANAGER,
            scopes=["candidate_token"],
            key="offboarding-candidate-token",
        )
        denied = call_tool(
            client,
            str(candidate["token"]),
            "initiate_resignation",
            {"resignation_date": "2026-06-15", "ground": "standard"},
            dry_run=True,
        )
        assert denied.status_code == 403
        assert denied.json()["code"] == "scope_insufficient"
        assert count(seeded.engine, "offboarding_cases") == 1


def test_complete_task_assignment_version_replay_and_no_early_revocation(
    seeded: MigratedDb,
) -> None:
    grant_agent_administrator(seeded.engine)
    with agent_client(seeded) as client:
        owner_csrf = login(client, OWNER)
        manager = issue_token(
            client, owner_csrf, user=MANAGER, scopes=["task_owner"], key="offboarding-task-token"
        )
        raw = str(manager["token"])
        foreign = call_tool(
            client,
            raw,
            "complete_task",
            {
                "offboarding_case_id": str(CASE_ID),
                "task_id": str(ACCESS_TASK),
                "evidence": {"kind": "note", "note": "not mine"},
                "expected_version": 0,
            },
            dry_run=True,
        )
        assert foreign.status_code == 403
        assert foreign.json()["code"] == "task_not_assigned"

        arguments = {
            "offboarding_case_id": str(CASE_ID),
            "task_id": str(HANDOVER_TASK),
            "evidence": {"kind": "note", "note": "Handover complete"},
            "expected_version": 0,
        }
        document_denied = call_tool(
            client,
            raw,
            "complete_task",
            {
                **arguments,
                "evidence": {
                    "kind": "document",
                    "document_id": str(MATERNITY_DOCUMENT_ID),
                },
            },
            dry_run=True,
        )
        assert document_denied.status_code == 403, document_denied.text
        preview_response = call_tool(client, raw, "complete_task", arguments, dry_run=True)
        assert preview_response.status_code == 200, preview_response.text
        preview = preview_response.json()
        assert preview["preview"]["task"]["id"] == str(HANDOVER_TASK)
        assert preview["preview"]["offboarding_case_status"] == "notice_running"
        assert preview["preview"]["next_case_status"] == "handover"
        assert preview["preview"]["remaining_tasks"] == 4

        confirmed = call_tool(
            client,
            raw,
            "complete_task",
            arguments,
            dry_run=False,
            key="offboarding-task-confirm-0001",
            preview=preview,
        )
        assert confirmed.status_code == 200, confirmed.text
        applied = confirmed.json()
        assert applied["idempotency"]["replayed"] is False
        assert applied["result"]["task_status"] == "done"
        assert applied["result"]["case_status"] == "handover"
        assert applied["result"]["remaining_tasks"] == 4

        replay = call_tool(
            client,
            raw,
            "complete_task",
            arguments,
            dry_run=False,
            key="offboarding-task-confirm-0001",
            preview=preview,
        )
        assert replay.status_code == 200, replay.text
        assert replay.json()["idempotency"]["replayed"] is True
        assert replay.json()["result"]["task_id"] == applied["result"]["task_id"]

        again = call_tool(client, raw, "complete_task", arguments, dry_run=True)
        assert again.status_code == 409
        assert again.json()["code"] in {"task_already_done", "version_mismatch"}

        accountant = issue_token(
            client,
            owner_csrf,
            user=ACCOUNTANT,
            scopes=["task_owner"],
            key="offboarding-payroll-token",
        )
        payroll_preview = call_tool(
            client,
            str(accountant["token"]),
            "complete_task",
            {
                "offboarding_case_id": str(CASE_ID),
                "task_id": str(PAYROLL_TASK),
                "evidence": {"kind": "note", "note": "settled"},
                "expected_version": 0,
            },
            dry_run=True,
        )
        assert payroll_preview.status_code == 200, payroll_preview.text
        assert payroll_preview.json()["preview"]["next_case_status"] == "settled"
        mismatch = call_tool(
            client,
            str(accountant["token"]),
            "complete_task",
            {
                "offboarding_case_id": str(CASE_ID),
                "task_id": str(PAYROLL_TASK),
                "evidence": {"kind": "note", "note": "settled"},
                "expected_version": 1,
            },
            dry_run=True,
        )
        assert mismatch.status_code == 409
        assert mismatch.json()["code"] == "version_mismatch"

        director = issue_token(
            client,
            owner_csrf,
            user=DIRECTOR,
            scopes=["task_owner"],
            key="offboarding-access-token",
        )
        access_arguments = {
            "offboarding_case_id": str(CASE_ID),
            "task_id": str(ACCESS_TASK),
            "evidence": {
                "kind": "document",
                "document_id": str(MATERNITY_DOCUMENT_ID),
            },
            "expected_version": 0,
        }
        missing_document = call_tool(
            client,
            str(director["token"]),
            "complete_task",
            {
                **access_arguments,
                "evidence": {"kind": "document", "document_id": str(uuid4())},
            },
            dry_run=True,
        )
        assert missing_document.status_code == 404
        access_preview = call_tool(
            client, str(director["token"]), "complete_task", access_arguments, dry_run=True
        )
        assert access_preview.status_code == 200, access_preview.text
        access_confirmed = call_tool(
            client,
            str(director["token"]),
            "complete_task",
            access_arguments,
            dry_run=False,
            key="offboarding-access-confirm-0001",
            preview=access_preview.json(),
        )
        assert access_confirmed.status_code == 200, access_confirmed.text
        assert (
            scalar(
                seeded.engine, "SELECT status FROM users WHERE id = :user", user=user_id(LEAVING)
            )
            == "active"
        )
        assert (
            scalar(
                seeded.engine, "SELECT status FROM offboarding_cases WHERE id = :case", case=CASE_ID
            )
            == "handover"
        )


def test_get_offboarding_status_is_scoped(seeded: MigratedDb) -> None:
    grant_agent_administrator(seeded.engine)
    with agent_client(seeded) as client:
        owner_csrf = login(client, OWNER)
        # A second case without a task for this owner is not visible to the task owner.
        finance_csrf = login(client, FINANCE_MANAGER)
        created = client.post(
            "/api/v1/me/resignation",
            json={"resignation_date": "2026-06-15", "ground": "standard"},
            headers={
                "X-CSRF-Token": finance_csrf,
                "Idempotency-Key": "offboarding-status-finance-case-0001",
            },
        )
        assert created.status_code == 201, created.text
        owner_csrf = login(client, OWNER)
        employee = issue_token(
            client, owner_csrf, user=LEAVING, scopes=["employee"], key="offboarding-status-employee"
        )
        own = call_tool(
            client,
            str(employee["token"]),
            "get_offboarding_status",
            {"employee_id": str(employee_id(LEAVING))},
            dry_run=False,
        )
        assert own.status_code == 200, own.text
        own_body = own.json()["result"]
        assert own_body["employee_id"] == str(employee_id(LEAVING))
        assert own_body["compensation"]["unused_leave_days"] == 25.0
        assert len(own_body["checklist"]) == 6

        other = call_tool(
            client,
            str(employee["token"]),
            "get_offboarding_status",
            {"employee_id": str(employee_id(FINANCE_MANAGER))},
            dry_run=False,
        )
        assert other.status_code == 403

        missing = call_tool(
            client,
            str(employee["token"]),
            "get_offboarding_status",
            {"offboarding_case_id": str(uuid4())},
            dry_run=False,
        )
        assert missing.status_code == 404

        manager = issue_token(
            client,
            owner_csrf,
            user=MANAGER,
            scopes=["task_owner"],
            key="offboarding-status-manager",
        )
        scoped = call_tool(
            client,
            str(manager["token"]),
            "get_offboarding_status",
            {"offboarding_case_id": str(CASE_ID)},
            dry_run=False,
        )
        assert scoped.status_code == 200, scoped.text
        scoped_body = scoped.json()["result"]
        assert scoped_body["compensation"] == {}
        assert len(scoped_body["checklist"]) == 1
        assert scoped_body["checklist"][0]["assigned_user_id"] == str(user_id(MANAGER))

        hidden = call_tool(
            client,
            str(manager["token"]),
            "get_offboarding_status",
            {"employee_id": str(employee_id(FINANCE_MANAGER))},
            dry_run=False,
        )
        assert hidden.status_code == 403

        director = issue_token(
            client,
            owner_csrf,
            user=DIRECTOR,
            scopes=["director", "hr"],
            key="offboarding-status-director",
        )
        full = call_tool(
            client,
            str(director["token"]),
            "get_offboarding_status",
            {"employee_id": str(employee_id(LEAVING))},
            dry_run=False,
        )
        assert full.status_code == 200, full.text
        assert len(full.json()["result"]["checklist"]) == 6
        assert "unused_leave_days" in full.json()["result"]["compensation"]

        accountant = issue_token(
            client,
            owner_csrf,
            user=ACCOUNTANT,
            scopes=["employee", "accountant"],
            key="offboarding-status-accountant",
        )
        denied = call_tool(
            client,
            str(accountant["token"]),
            "get_offboarding_status",
            {"employee_id": str(employee_id(LEAVING))},
            dry_run=False,
        )
        assert denied.status_code == 403

    with seeded.engine.connect() as connection:
        row = (
            connection.execute(
                text(
                    "SELECT actor_type, on_behalf_of_user_id, after_state FROM audit_logs "
                    "WHERE action = 'agent.get_offboarding_status' ORDER BY chain_seq LIMIT 1"
                )
            )
            .mappings()
            .one()
        )
    assert row["actor_type"] == "agent"
    assert row["on_behalf_of_user_id"] == user_id(LEAVING)
    assert row["after_state"]["tool"] == "get_offboarding_status"
