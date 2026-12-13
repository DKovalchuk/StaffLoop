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
