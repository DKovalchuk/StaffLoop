"""Shared API helpers for leave acceptance at the request boundary (T16b)."""

from __future__ import annotations

from datetime import date, datetime
from zoneinfo import ZoneInfo

from fastapi.testclient import TestClient
from sqlalchemy import text

from staffloop.bootstrap.app import create_app
from staffloop.bootstrap.seed.personas import user_id
from staffloop.bootstrap.settings import Settings
from staffloop.core.clock import FixedClock
from tests.integration.support import MigratedDb

DEMO = datetime(2026, 6, 15, 9, 0, tzinfo=ZoneInfo("Europe/Chisinau"))
EARLY = datetime(2026, 3, 1, 9, 0, tzinfo=ZoneInfo("Europe/Chisinau"))
EMPLOYEE = 7
MANAGER = 4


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


def submit(
    client: TestClient,
    csrf: str,
    key: str,
    start: str,
    end: str,
    *,
    absence: str = "annual",
    **extra: object,
):
    payload: dict[str, object] = {
        "absence_type": absence,
        "start_date": start,
        "end_date": end,
        "reason": "acceptance scenario",
    }
    payload.update(extra)
    return client.post("/api/v1/me/requests", json=payload, headers=headers(csrf, key))


def read_trace(client: TestClient, request_id: str) -> dict[str, object]:
    response = client.get(f"/api/v1/requests/{request_id}/trace")
    assert response.status_code == 200, response.text
    return response.json()


def annual_balance(seeded: MigratedDb, employee: int = EMPLOYEE) -> tuple[object, object]:
    with seeded.engine.connect() as connection:
        row = connection.execute(
            text(
                "SELECT b.pending_days, b.used_days FROM leave_balances b "
                "JOIN absence_types t ON t.id = b.absence_type_id "
                "WHERE t.code = 'annual' AND b.employee_id = "
                "(SELECT id FROM employees WHERE person_id = "
                "(SELECT person_id FROM users WHERE id = :user) LIMIT 1)"
            ),
            {"user": user_id(employee)},
        ).one()
    return row.pending_days, row.used_days


def set_annual_employee(
    seeded: MigratedDb,
    *,
    hire_date: date,
    used: str = "0.00",
    pending: str = "0.00",
    employee: int = EMPLOYEE,
) -> None:
    """Move a seeded employee into a first-year hire date and reset the annual ledger."""
    with seeded.engine.begin() as connection:
        employee_id = connection.execute(
            text(
                "SELECT id FROM employees WHERE person_id = "
                "(SELECT person_id FROM users WHERE id = :user)"
            ),
            {"user": user_id(employee)},
        ).scalar_one()
        connection.execute(
            text("UPDATE employees SET hire_date = :hire WHERE id = :id"),
            {"hire": hire_date, "id": employee_id},
        )
        connection.execute(
            text(
                "UPDATE leave_balances SET used_days = :used, pending_days = :pending "
                "WHERE employee_id = :id AND absence_type_id = "
                "(SELECT id FROM absence_types WHERE code = 'annual')"
            ),
            {"used": used, "pending": pending, "id": employee_id},
        )


def grant_time_off(seeded: MigratedDb, *, employee: int = EMPLOYEE, hours: str = "16.00") -> None:
    """Create the policy-only time-off quota used by the API scenario."""
    with seeded.engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO leave_balances "
                "(organization_id, employee_id, absence_type_id, period_year, unit, "
                " entitlement_days) "
                "SELECT e.organization_id, e.id, t.id, 2026, 'hours', :hours "
                "FROM employees e, absence_types t "
                "WHERE e.person_id = (SELECT person_id FROM users WHERE id = :user) "
                "AND t.code = 'time_off'"
            ),
            {"user": user_id(employee), "hours": hours},
        )


def time_off_balance(seeded: MigratedDb, employee: int = EMPLOYEE) -> tuple[object, object]:
    with seeded.engine.connect() as connection:
        row = connection.execute(
            text(
                "SELECT b.pending_days, b.used_days FROM leave_balances b "
                "JOIN absence_types t ON t.id = b.absence_type_id "
                "WHERE t.code = 'time_off' AND b.employee_id = "
                "(SELECT id FROM employees WHERE person_id = "
                "(SELECT person_id FROM users WHERE id = :user) LIMIT 1)"
            ),
            {"user": user_id(employee)},
        ).one()
    return row.pending_days, row.used_days
