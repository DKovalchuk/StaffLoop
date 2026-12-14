"""Offboarding UI: resignation form/result and the P09 board (T09 frontend)."""

from __future__ import annotations

from datetime import datetime
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from staffloop.bootstrap.app import create_app
from staffloop.bootstrap.seed import seed_all
from staffloop.bootstrap.seed.personas import user_id
from staffloop.bootstrap.settings import Settings
from staffloop.core.clock import FixedClock
from tests.integration.support import MigratedDb

pytestmark = [pytest.mark.integration, pytest.mark.acceptance]

LOCAL = ZoneInfo("Europe/Chisinau")
DEMO = datetime(2026, 6, 15, 9, 0, tzinfo=LOCAL)
EMPLOYEE = 6
MANAGER = 4
DIRECTOR = 1
ACCOUNTANT = 12


@pytest.fixture
def seeded(migrated_db: MigratedDb) -> MigratedDb:
    seed_all(migrated_db.engine)
    return migrated_db


def client_for(seeded: MigratedDb) -> TestClient:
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


def count(engine: object, sql: str, **params: object) -> object:
    with engine.connect() as connection:  # type: ignore[attr-defined]
        return connection.execute(text(sql), params).scalar_one()


def test_resignation_form_creates_the_case_and_renders_the_result(
    seeded: MigratedDb,
) -> None:
    with client_for(seeded) as client:
        csrf = login(client, EMPLOYEE)
        page = client.get("/me/requests?view=resignation&lang=en")
        assert page.status_code == 200
        assert 'data-testid="resignation-form"' in page.text
        assert 'name="resignation_date"' in page.text

        response = client.post(
            "/me/resignation",
            data={
                "resignation_date": "2026-06-15",
                "ground": "standard",
                "reason": "Relocation",
                "handover_note": "Dossier handover is ready",
                "_csrf": csrf,
                "_idempotency_key": uuid4().hex,
            },
            follow_redirects=False,
        )
        assert response.status_code == 303, response.text
        location = response.headers["location"]
        assert "resignation=" in location
        result = client.get(f"{location}&lang=en")
        assert result.status_code == 200
        assert 'data-testid="resignation-result"' in result.text
        assert "29 June 2026" in result.text
        assert "14" in result.text
        assert "Natalia" not in result.text  # self view, not the HR board

    assert (
        count(
            seeded.engine,
            "SELECT count(*) FROM offboarding_cases WHERE employee_id = "
            "(SELECT id FROM employees WHERE person_id = "
            "(SELECT person_id FROM users WHERE id = :user))",
            user=user_id(EMPLOYEE),
        )
        == 1
    )


def test_resignation_requires_csrf(seeded: MigratedDb) -> None:
    with client_for(seeded) as client:
        login(client, EMPLOYEE)
        response = client.post(
            "/me/resignation",
            data={"resignation_date": "2026-06-15", "ground": "standard"},
            follow_redirects=False,
        )
    assert response.status_code == 403
    assert "csrf" in response.text.lower()


def test_director_sees_the_board_and_can_complete_a_task(seeded: MigratedDb) -> None:
    case_id = count(
        seeded.engine,
        "SELECT id FROM offboarding_cases WHERE case_no = 'OFF-2026-001'",
    )
    task = None
    with seeded.engine.connect() as connection:
        task = connection.execute(
            text(
                "SELECT id, version FROM lifecycle_tasks WHERE offboarding_case_id = :case "
                "AND task_type = 'access_revocation'"
            ),
            {"case": case_id},
        ).one()

    with client_for(seeded) as client:
        csrf = login(client, DIRECTOR)
        board = client.get(f"/hr/offboarding?case_id={case_id}&lang=en")
        assert board.status_code == 200, board.text
        assert "Natalia Cojocaru" in board.text
        assert "Notice running" in board.text
        assert "Access revocation" in board.text
        assert 'data-testid="task-form-' + str(task.id) + '"' in board.text

        response = client.post(
            f"/hr/offboarding/{case_id}/tasks/{task.id}/complete",
            data={
                "evidence_kind": "note",
                "evidence_note": "Mailbox and dossier access removed",
                "document_id": "",
                "expected_version": str(task.version),
                "_csrf": csrf,
                "_idempotency_key": uuid4().hex,
            },
            follow_redirects=False,
        )
        assert response.status_code == 303, response.text
        refreshed = client.get("/hr/offboarding?lang=en")
        assert "Handover" in refreshed.text

    status = count(
        seeded.engine,
        "SELECT status FROM offboarding_cases WHERE id = :case",
        case=case_id,
    )
    assert status == "handover"


def test_task_owner_sees_only_their_tasks_and_a_stranger_is_denied(
    seeded: MigratedDb,
) -> None:
    with client_for(seeded) as client:
        login(client, MANAGER)
        manager_board = client.get("/hr/offboarding?lang=en")
        assert manager_board.status_code == 200
        assert "Hand over active cases" in manager_board.text
        assert "Access revocation" not in manager_board.text

        employee_csrf = login(client, EMPLOYEE)
        denied = client.get("/hr/offboarding")
        assert denied.status_code == 403

        case_id = count(
            seeded.engine,
            "SELECT id FROM offboarding_cases WHERE case_no = 'OFF-2026-001'",
        )
        with seeded.engine.connect() as connection:
            access_task = connection.execute(
                text(
                    "SELECT id, version FROM lifecycle_tasks WHERE offboarding_case_id = :case "
                    "AND task_type = 'access_revocation'"
                ),
                {"case": case_id},
            ).one()
        forbidden = client.post(
            f"/hr/offboarding/{case_id}/tasks/{access_task.id}/complete",
            data={
                "evidence_kind": "note",
                "evidence_note": "not mine",
                "document_id": "",
                "expected_version": str(access_task.version),
                "_csrf": employee_csrf,
                "_idempotency_key": uuid4().hex,
            },
            follow_redirects=False,
        )
        assert forbidden.status_code == 403


def test_accountant_sees_the_payroll_task(seeded: MigratedDb) -> None:
    case_id = count(
        seeded.engine,
        "SELECT id FROM offboarding_cases WHERE case_no = 'OFF-2026-001'",
    )
    with client_for(seeded) as client:
        login(client, ACCOUNTANT)
        board = client.get(f"/hr/offboarding?case_id={case_id}&lang=en")
    assert board.status_code == 200
    assert "Final settlement and unused leave" in board.text


def test_unknown_status_and_case_are_rejected(seeded: MigratedDb) -> None:
    with client_for(seeded) as client:
        login(client, DIRECTOR)
        assert client.get("/hr/offboarding?status=bogus").status_code == 422
        assert client.get("/hr/offboarding?case_id=not-a-uuid").status_code == 422
        assert client.get(f"/hr/offboarding?case_id={uuid4()}").status_code == 404


def test_manager_and_accountant_complete_their_own_tasks(seeded: MigratedDb) -> None:
    case_id = count(
        seeded.engine,
        "SELECT id FROM offboarding_cases WHERE case_no = 'OFF-2026-001'",
    )
    with seeded.engine.connect() as connection:
        handover = connection.execute(
            text(
                "SELECT id, version FROM lifecycle_tasks WHERE offboarding_case_id = :case "
                "AND task_type = 'handover'"
            ),
            {"case": case_id},
        ).one()
        payroll = connection.execute(
            text(
                "SELECT id, version FROM lifecycle_tasks WHERE offboarding_case_id = :case "
                "AND task_type = 'payroll'"
            ),
            {"case": case_id},
        ).one()

    with client_for(seeded) as client:
        manager_csrf = login(client, MANAGER)
        manager_response = client.post(
            f"/hr/offboarding/{case_id}/tasks/{handover.id}/complete",
            data={
                "evidence_kind": "signature",
                "evidence_note": "Dossier handover signed",
                "document_id": "",
                "expected_version": str(handover.version),
                "_csrf": manager_csrf,
                "_idempotency_key": uuid4().hex,
            },
            follow_redirects=False,
        )
        assert manager_response.status_code == 303, manager_response.text
        manager_view = client.get(
            f"/hr/offboarding?case_id={case_id}&flash=offboarding_task_completed&lang=en",
            follow_redirects=True,
        )
        assert manager_view.status_code == 200, manager_view.text
        assert "Hand over active cases" in manager_view.text

        accountant_csrf = login(client, ACCOUNTANT)
        accountant_response = client.post(
            f"/hr/offboarding/{case_id}/tasks/{payroll.id}/complete",
            data={
                "evidence_kind": "note",
                "evidence_note": "Final settlement checked",
                "document_id": "",
                "expected_version": str(payroll.version),
                "_csrf": accountant_csrf,
                "_idempotency_key": uuid4().hex,
            },
            follow_redirects=False,
        )
        assert accountant_response.status_code == 303, accountant_response.text

    assert (
        count(
            seeded.engine,
            "SELECT status FROM lifecycle_tasks WHERE id = :task",
            task=handover.id,
        )
        == "done"
    )
    assert (
        count(
            seeded.engine,
            "SELECT status FROM lifecycle_tasks WHERE id = :task",
            task=payroll.id,
        )
        == "done"
    )


def test_empty_filter_and_stale_task_are_rendered(seeded: MigratedDb) -> None:
    case_id = count(
        seeded.engine,
        "SELECT id FROM offboarding_cases WHERE case_no = 'OFF-2026-001'",
    )
    with seeded.engine.connect() as connection:
        task = connection.execute(
            text(
                "SELECT id, version FROM lifecycle_tasks WHERE offboarding_case_id = :case "
                "AND task_type = 'access_revocation'"
            ),
            {"case": case_id},
        ).one()

    with client_for(seeded) as client:
        csrf = login(client, DIRECTOR)
        empty = client.get("/hr/offboarding?status=archived&lang=en")
        assert empty.status_code == 200
        assert "No offboarding cases" in empty.text

        stale = client.post(
            f"/hr/offboarding/{case_id}/tasks/{task.id}/complete",
            data={
                "evidence_kind": "note",
                "evidence_note": "Stale form",
                "document_id": "",
                "expected_version": str(task.version + 1),
                "_csrf": csrf,
                "_idempotency_key": uuid4().hex,
            },
            follow_redirects=False,
        )
        assert stale.status_code == 409
        assert "The case changed" in stale.text


def test_invalid_resignation_fields_rerender_the_form(seeded: MigratedDb) -> None:
    with client_for(seeded) as client:
        csrf = login(client, EMPLOYEE)
        response = client.post(
            "/me/resignation?lang=en",
            data={
                "resignation_date": "",
                "ground": "bogus",
                "requested_last_working_day": "not-a-date",
                "reason": "x" * 1001,
                "handover_note": "y" * 2001,
                "_csrf": csrf,
                "_idempotency_key": uuid4().hex,
            },
            follow_redirects=False,
        )
    assert response.status_code == 422
    assert "Enter valid dates" in response.text or "valid dates" in response.text.lower()
    assert 'data-testid="resignation-form"' in response.text


def test_task_validation_document_errors_and_htmx(seeded: MigratedDb) -> None:
    case_id = count(
        seeded.engine,
        "SELECT id FROM offboarding_cases WHERE case_no = 'OFF-2026-001'",
    )
    with seeded.engine.connect() as connection:
        task = connection.execute(
            text(
                "SELECT id, version FROM lifecycle_tasks WHERE offboarding_case_id = :case "
                "AND task_type = 'access_revocation'"
            ),
            {"case": case_id},
        ).one()

    with client_for(seeded) as client:
        csrf = login(client, DIRECTOR)
        partial = client.get("/hr/offboarding", headers={"HX-Request": "true"})
        assert partial.status_code == 200
        assert "<!doctype html>" not in partial.text.lower()

        invalid = client.post(
            f"/hr/offboarding/{case_id}/tasks/{task.id}/complete?lang=en",
            data={
                "evidence_kind": "bogus",
                "evidence_note": "",
                "document_id": "not-a-uuid",
                "expected_version": "not-a-number",
                "_csrf": csrf,
                "_idempotency_key": "short",
            },
            follow_redirects=False,
        )
        assert invalid.status_code == 422
        assert "Check the highlighted fields" in invalid.text

        bad_document = client.post(
            f"/hr/offboarding/{case_id}/tasks/{task.id}/complete?lang=en",
            data={
                "evidence_kind": "document",
                "evidence_note": "",
                "document_id": "not-a-uuid",
                "expected_version": str(task.version),
                "_csrf": csrf,
                "_idempotency_key": uuid4().hex,
            },
            follow_redirects=False,
        )
        assert bad_document.status_code == 422

        htmx = client.post(
            f"/hr/offboarding/{case_id}/tasks/{task.id}/complete",
            headers={"HX-Request": "true"},
            data={
                "evidence_kind": "signature",
                "evidence_note": "Signed in person",
                "document_id": "",
                "expected_version": str(task.version),
                "_csrf": csrf,
                "_idempotency_key": uuid4().hex,
            },
            follow_redirects=False,
        )
        assert htmx.status_code == 204
        assert htmx.headers["HX-Redirect"].startswith("/hr/offboarding?case_id=")
