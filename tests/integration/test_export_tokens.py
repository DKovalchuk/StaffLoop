"""Export download tokens: single-use exchange, scoping and read_access_export audit (T21a)."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from pathlib import Path
from uuid import UUID, uuid4

import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from staffloop.application.agent_tools.export_tokens import ExportTokenService
from staffloop.bootstrap.app import create_app
from staffloop.bootstrap.seed import seed_all
from staffloop.bootstrap.seed.employment import employee_id
from staffloop.bootstrap.seed.personas import ORG_ID, user_id
from staffloop.bootstrap.settings import Settings
from staffloop.core.clock import BUSINESS_TIMEZONE, FixedClock
from staffloop.domain.documents_notifications.payroll import ExportKind
from staffloop.infrastructure.db.tables.absences import absence_types, absences
from staffloop.infrastructure.db.tables.documents import payroll_export_rows
from staffloop.infrastructure.db.uow import SqlUnitOfWorkFactory
from tests.integration.support import ROOT, MigratedDb

pytestmark = pytest.mark.integration

NOW = datetime(2026, 3, 31, 10, 0, tzinfo=BUSINESS_TIMEZONE)
PERIOD = date(2026, 3, 1)
ACCOUNTANT = 12
DIRECTOR = 1
HR = 2
EMPLOYEE = 6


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
                generated_at=NOW,
            )
        )
    return migrated_db


def client_for(seeded: MigratedDb, *, now: datetime = NOW) -> TestClient:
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
    app.state.clock = FixedClock(now)
    return TestClient(app)


def login(client: TestClient, index: int) -> None:
    response = client.post(
        "/api/v1/auth/login", json={"mode": "demo", "user_id": str(user_id(index))}
    )
    assert response.status_code == 200, response.text


def issue_token(
    seeded: MigratedDb,
    *,
    user_index: int = ACCOUNTANT,
    kind: ExportKind = ExportKind.BORDEROU,
    period: date = PERIOD,
    agent_token_id: UUID | None = None,
) -> str:
    service = ExportTokenService(SqlUnitOfWorkFactory(seeded.engine), clock=FixedClock(NOW))
    issued = service.issue(
        organization_id=ORG_ID,
        user_id=user_id(user_index),
        period_month=period,
        export_kind=kind,
        agent_token_id=agent_token_id,
    )
    return issued.raw


def insert_agent_token(seeded: MigratedDb, user_index: int = ACCOUNTANT) -> UUID:
    token_id = uuid4()
    with seeded.engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO agent_tokens (id, organization_id, user_id, name, token_prefix, "
                "token_hash, scopes, status, expires_at, created_at, updated_at) "
                "VALUES (:id, :org, :user, 'export-test', :prefix, :hash, "
                "ARRAY['accountant'], 'active', '2026-12-01T00:00:00Z', "
                "'2026-06-01T00:00:00Z', '2026-06-01T00:00:00Z')"
            ),
            {
                "id": token_id,
                "org": ORG_ID,
                "user": user_id(user_index),
                "prefix": f"sl_agent_{token_id}",
                "hash": "c" * 64,
            },
        )
    return token_id


def get_export(client: TestClient, kind: str, period: str, token: str | None = None) -> object:
    url = f"/api/v1/exports/{kind}?period={period}"
    if token is not None:
        url = f"{url}&download_token={token}"
    return client.get(url)


def test_export_token_is_single_use_and_audited(seeded: MigratedDb) -> None:
    agent_token_id = insert_agent_token(seeded)
    raw = issue_token(seeded, agent_token_id=agent_token_id)
    with client_for(seeded) as client:
        login(client, ACCOUNTANT)
        first = get_export(client, "borderou", "2026-03", raw)
        second = get_export(client, "borderou", "2026-03", raw)
    assert first.status_code == 200, first.text
    assert first.headers["x-export-row-count"] == "1"
    assert first.headers["x-export-sha256"]
    assert first.headers["x-export-id"]
    assert first.content.startswith(b"\xef\xbb\xbf")
    header = first.content.decode("utf-8-sig").split("\r\n")[0]
    assert "diagnosis" not in header
    assert "notes" not in header
    assert "medical" not in header
    assert second.status_code == 401
    assert second.json()["code"] == "export_token_invalid"

    with seeded.engine.connect() as connection:
        row = (
            connection.execute(
                text(
                    "SELECT actor_type, actor_user_id, agent_token_id, entity_id, after_state "
                    "FROM audit_logs WHERE action = 'read_access_export' "
                    "ORDER BY chain_seq DESC LIMIT 1"
                )
            )
            .mappings()
            .one()
        )
    assert row["actor_type"] == "user"
    assert row["actor_user_id"] == user_id(ACCOUNTANT)
    assert row["agent_token_id"] == agent_token_id
    assert row["entity_id"] == UUID(first.headers["x-export-id"])
    assert row["after_state"]["period"] == "2026-03"
    assert row["after_state"]["kind"] == "borderou"
    assert row["after_state"]["row_count"] == 1
    assert row["after_state"]["sha256"] == first.headers["x-export-sha256"]


def test_export_token_binding_expiry_and_invalid_formats(seeded: MigratedDb) -> None:
    wrong_user_token = issue_token(seeded)
    with client_for(seeded) as client:
        login(client, DIRECTOR)
        denied = get_export(client, "borderou", "2026-03", wrong_user_token)
        login(client, ACCOUNTANT)
        wrong_kind = get_export(client, "pontaj", "2026-03", issue_token(seeded))
        wrong_period = get_export(client, "borderou", "2026-02", issue_token(seeded))
        malformed = get_export(client, "borderou", "2026-03", "not-a-token")
    assert denied.status_code == 401
    assert wrong_kind.status_code == 401
    assert wrong_period.status_code == 401
    assert malformed.status_code == 401
    assert denied.json()["code"] == "export_token_invalid"

    expired = issue_token(seeded)
    with client_for(seeded, now=NOW + timedelta(seconds=301)) as client:
        login(client, ACCOUNTANT)
        response = get_export(client, "borderou", "2026-03", expired)
    assert response.status_code == 401
    assert response.json()["code"] == "export_token_invalid"


def test_role_only_export_path_allows_accountant_hr_and_director(seeded: MigratedDb) -> None:
    with client_for(seeded) as client:
        login(client, ACCOUNTANT)
        accountant = get_export(client, "borderou", "2026-03")
        login(client, DIRECTOR)
        director = get_export(client, "borderou", "2026-03")
        future = get_export(client, "borderou", "2027-01")
        malformed = get_export(client, "borderou", "2026-13")
        login(client, EMPLOYEE)
        employee = get_export(client, "borderou", "2026-03")
        anonymous = TestClient(client.app).get("/api/v1/exports/borderou?period=2026-03")
    assert accountant.status_code == 200, accountant.text
    assert director.status_code == 200, director.text
    assert employee.status_code == 403
    assert anonymous.status_code == 401
    assert future.status_code == 422
    assert malformed.status_code == 422

    with seeded.engine.begin() as connection:
        connection.execute(
            text(
                "UPDATE users SET status = 'active', deactivated_at = NULL, "
                "deactivation_reason = NULL WHERE id = :id"
            ),
            {"id": user_id(HR)},
        )
    with client_for(seeded) as client:
        login(client, HR)
        hr = get_export(client, "borderou", "2026-03")
    assert hr.status_code == 200, hr.text
