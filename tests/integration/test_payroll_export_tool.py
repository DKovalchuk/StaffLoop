"""`export_payroll` agent tool: allow/deny, determinism, token exchange and audit (T21a)."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from staffloop.bootstrap.app import create_app
from staffloop.bootstrap.seed import seed_all
from staffloop.bootstrap.seed.employment import employee_id
from staffloop.bootstrap.seed.personas import FIN_UNIT_ID, MGMT_UNIT_ID, ORG_ID, user_id
from staffloop.bootstrap.settings import Settings
from staffloop.core.clock import FixedClock
from staffloop.domain.administration.assignment import AssignmentScope, UserRoleAssignment
from staffloop.domain.administration.role import Role, RoleScopeKind
from staffloop.infrastructure.db.repositories.administration import (
    SqlRoleRepository,
    SqlUserRoleAssignmentRepository,
)
from staffloop.infrastructure.db.tables.absences import absence_types, absences
from staffloop.infrastructure.db.tables.documents import payroll_export_rows
from tests.integration.support import ROOT, MigratedDb

pytestmark = pytest.mark.integration

LOCAL = ZoneInfo("Europe/Chisinau")
DEMO = datetime(2026, 6, 15, 9, 0, tzinfo=LOCAL)
DEMO_UTC = datetime(2026, 6, 15, 6, 0, tzinfo=UTC)
OWNER = 14
DIRECTOR = 1
EMPLOYEE = 6
ACCOUNTANT = 12
PERIOD = date(2026, 3, 1)
ADMIN_ROLE_ID = UUID("2c000000-0000-4000-8000-0000000000f2")


@pytest.fixture
def seeded(migrated_db: MigratedDb) -> MigratedDb:
    seed_all(migrated_db.engine)
    absence_id = uuid4()
    with Session(migrated_db.engine) as session, session.begin():
        type_id = session.execute(
            sa.select(absence_types.c.id).where(absence_types.c.code == "annual")
        ).scalar_one()
        session.execute(
            sa.insert(absences).values(
                id=absence_id,
                organization_id=ORG_ID,
                employee_id=employee_id(1),
                absence_type_id=type_id,
                status="active",
                starts_on=date(2026, 3, 2),
                ends_on=date(2026, 3, 3),
                unit="calendar_days",
                days_count=2,
                working_days_count=2,
                hours_count=0,
                coverage_alert=False,
            )
        )
        session.execute(
            sa.insert(payroll_export_rows).values(
                id=uuid4(),
                organization_id=ORG_ID,
                employee_id=employee_id(1),
                absence_id=absence_id,
                export_kind="borderou",
                period_month=PERIOD,
                pay_code="ANN",
                absence_type_code="annual",
                days=2,
                generated_at=datetime(2026, 3, 31, 10, 0, tzinfo=UTC),
            )
        )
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
                reason="export tool test administrator",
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
        documents_root=str(Path(ROOT) / "var" / "documents"),
        templates_root=str(ROOT),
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
            "name": f"export-{user}",
            "scopes": scopes,
            "ttl_hours": 8,
        },
        headers={"X-CSRF-Token": csrf, "Idempotency-Key": key},
    )
    assert response.status_code == 201, response.text
    return response.json()


def call_tool(client: TestClient, raw_token: str, arguments: dict[str, Any]) -> object:
    return client.post(
        "/api/v1/agent/tools/export_payroll",
        json={"arguments": arguments, "dry_run": False},
        headers={"Authorization": f"Bearer {raw_token}"},
    )


def test_export_payroll_returns_deterministic_summary_and_exchanges_token(
    seeded: MigratedDb,
) -> None:
    grant_agent_administrator(seeded.engine)
    with agent_client(seeded) as client:
        owner_csrf = login(client, OWNER)
        token = issue_token(
            client,
            owner_csrf,
            user=ACCOUNTANT,
            scopes=["accountant"],
            key="export-payroll-token",
        )
        raw = str(token["token"])
        token_id = UUID(str(token["token_view"]["id"]))
        arguments = {"period": "2026-03", "export": "borderou"}
        first = call_tool(client, raw, arguments)
        second = call_tool(client, raw, arguments)
        assert first.status_code == 200, first.text
        first_body = first.json()["result"]
        second_body = second.json()["result"]
        assert first_body["row_count"] == 1
        assert first_body["sha256"] == second_body["sha256"]
        assert first_body["export"] == "borderou"
        assert first_body["period"] == "2026-03"
        assert first_body["content_type"] == "text/csv"
        assert first_body["download_path"] == "/api/v1/exports/borderou?period=2026-03"
        assert len(first_body["sha256"]) == 64
        assert first_body["download_token"].startswith("et_")
        assert first_body["export_id"] != second_body["export_id"]
        generated = datetime.fromisoformat(first_body["generated_at"])
        expires = datetime.fromisoformat(first_body["expires_at"])
        assert expires - generated == timedelta(seconds=300)

        login(client, ACCOUNTANT)
        download = client.get(
            f"{first_body['download_path']}&download_token={first_body['download_token']}"
        )
        assert download.status_code == 200, download.text
        assert download.headers["x-export-sha256"] == first_body["sha256"]
        assert download.headers["x-export-row-count"] == "1"
        header = download.content.decode("utf-8-sig").split("\r\n")[0]
        assert "diagnosis" not in header
        assert "notes" not in header
        assert "medical" not in header

    with seeded.engine.connect() as connection:
        tool_audit = (
            connection.execute(
                text(
                    "SELECT actor_type, on_behalf_of_user_id, after_state FROM audit_logs "
                    "WHERE agent_token_id = :token AND action = 'agent.export_payroll' "
                    "ORDER BY chain_seq DESC LIMIT 1"
                ),
                {"token": token_id},
            )
            .mappings()
            .one()
        )
        exchange_audit = (
            connection.execute(
                text(
                    "SELECT actor_type, agent_token_id, entity_id, after_state FROM audit_logs "
                    "WHERE action = 'read_access_export' ORDER BY chain_seq DESC LIMIT 1"
                )
            )
            .mappings()
            .one()
        )
    assert tool_audit["actor_type"] == "agent"
    assert tool_audit["on_behalf_of_user_id"] == user_id(ACCOUNTANT)
    assert tool_audit["after_state"]["period"] == "2026-03"
    assert tool_audit["after_state"]["kind"] == "borderou"
    assert tool_audit["after_state"]["row_count"] == 1
    assert tool_audit["after_state"]["sha256"] == first_body["sha256"]
    assert exchange_audit["actor_type"] == "user"
    assert exchange_audit["agent_token_id"] == token_id
    assert exchange_audit["entity_id"] == UUID(first_body["export_id"])
    assert exchange_audit["after_state"]["row_count"] == 1


def test_export_payroll_denies_non_accountants_and_invalid_period_or_unit(
    seeded: MigratedDb,
) -> None:
    grant_agent_administrator(seeded.engine)
    with agent_client(seeded) as client:
        owner_csrf = login(client, OWNER)
        director = issue_token(
            client,
            owner_csrf,
            user=DIRECTOR,
            scopes=["hr", "director"],
            key="export-director-token",
        )
        employee = issue_token(
            client,
            owner_csrf,
            user=EMPLOYEE,
            scopes=["employee"],
            key="export-employee-token",
        )
        accountant = issue_token(
            client,
            owner_csrf,
            user=ACCOUNTANT,
            scopes=["accountant"],
            key="export-accountant-token",
        )
        director_denied = call_tool(
            client, str(director["token"]), {"period": "2026-03", "export": "borderou"}
        )
        employee_denied = call_tool(
            client, str(employee["token"]), {"period": "2026-03", "export": "borderou"}
        )
        invalid_period = call_tool(
            client, str(accountant["token"]), {"period": "2026-13", "export": "borderou"}
        )
        future = call_tool(
            client, str(accountant["token"]), {"period": "2027-01", "export": "borderou"}
        )
        bad_unit = call_tool(
            client,
            str(accountant["token"]),
            {
                "period": "2026-03",
                "export": "borderou",
                "org_unit_id": str(uuid4()),
            },
        )
        other_unit = call_tool(
            client,
            str(accountant["token"]),
            {
                "period": "2026-03",
                "export": "borderou",
                "org_unit_id": str(FIN_UNIT_ID),
            },
        )
        own_unit = call_tool(
            client,
            str(accountant["token"]),
            {
                "period": "2026-03",
                "export": "borderou",
                "org_unit_id": str(MGMT_UNIT_ID),
            },
        )
    assert director_denied.status_code == 403
    assert director_denied.json()["code"] == "scope_insufficient"
    assert employee_denied.status_code == 403
    assert invalid_period.status_code == 422
    assert future.status_code == 422
    assert future.json()["code"] == "invalid_period"
    assert bad_unit.status_code == 403
    assert other_unit.status_code == 200
    assert other_unit.json()["result"]["row_count"] == 0
    assert own_unit.status_code == 200
    assert own_unit.json()["result"]["row_count"] == 1


def test_export_payroll_is_rate_limited_per_hour(seeded: MigratedDb) -> None:
    grant_agent_administrator(seeded.engine)
    with agent_client(seeded) as client:
        owner_csrf = login(client, OWNER)
        token = issue_token(
            client,
            owner_csrf,
            user=ACCOUNTANT,
            scopes=["accountant"],
            key="export-rate-token",
        )
        raw = str(token["token"])
        arguments = {"period": "2026-03", "export": "borderou"}
        responses = [call_tool(client, raw, arguments) for _ in range(10)]
        limited = call_tool(client, raw, arguments)
    assert all(response.status_code == 200 for response in responses)
    assert limited.status_code == 429
    assert limited.json()["code"] == "rate_limited"
    assert limited.headers["retry-after"]
