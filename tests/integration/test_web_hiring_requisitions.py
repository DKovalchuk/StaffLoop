"""Hiring requisitions UI (T17 P08a): board, 2-step wizard, RBAC, CSRF, i18n (AC-08)."""

from __future__ import annotations

import re
from datetime import datetime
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
DEMO_INSTANT = datetime(2026, 6, 15, 9, 0, tzinfo=LOCAL)
DIRECTOR = 1
HR = 2
EMPLOYEE = 3
MANAGER = 4
TECH_UNIT = "02000000-0000-4000-8000-000000000005"
POSITION = "03000000-0000-4000-8000-000000000014"
HIRING_MANAGER = "06000000-0000-4000-8000-000000000004"
API_ITEM_KEYS = {
    "id",
    "title",
    "org_unit_id",
    "position_id",
    "headcount",
    "term_type",
    "fte",
    "filled_count",
    "is_open",
    "hiring_manager_employee_id",
    "created_at",
    "version",
    "salary_min",
    "salary_max",
}


@pytest.fixture
def seeded(migrated_db: MigratedDb) -> MigratedDb:
    seed_all(migrated_db.engine)
    return migrated_db


def web_client(seeded: MigratedDb) -> TestClient:
    settings = Settings(
        _env_file=None,
        app_env="test",
        secret_key="test-secret-key",
        database_url=seeded.engine.url.render_as_string(hide_password=False),
        demo_mode=True,
        offline=True,
        strict_i18n=True,
    )
    app = create_app(settings)
    app.state.clock = FixedClock(DEMO_INSTANT)
    return TestClient(app)


def login(client: TestClient, index: int) -> None:
    response = client.post(
        "/auth/login",
        data={"mode": "demo", "user_id": str(user_id(index)), "next": "/me"},
        follow_redirects=False,
    )
    assert response.status_code == 303, response.text
    # Persist the English catalogs for the assertions that match user-facing text.
    assert client.get("/me?lang=en").status_code == 200


def csrf_token(client: TestClient) -> str:
    response = client.get("/api/v1/me")
    assert response.status_code == 200, response.text
    return str(response.json()["csrf_token"])


def count(engine: object, sql: str, **params: object) -> int:
    with engine.connect() as connection:  # type: ignore[attr-defined]
        return int(connection.execute(text(sql), params).scalar_one())


def scalar(engine: object, sql: str, **params: object) -> object:
    with engine.connect() as connection:  # type: ignore[attr-defined]
        return connection.execute(text(sql), params).scalar_one()


def _form(
    csrf: str,
    *,
    step: str = "2",
    title: str = "Backend Developer",
    headcount: str = "2",
    term_type: str = "indefinite",
    reason: str = "New product stream needs a second backend engineer",
    salary_min: str = "",
    salary_max: str = "",
    key: str = "hiring-ui-test-key-0001",
) -> dict[str, str]:
    return {
        "_csrf": csrf,
        "_step": step,
        "_idempotency_key": key,
        "title": title,
        "org_unit_id": TECH_UNIT,
        "position_id": POSITION,
        "headcount": headcount,
        "term_type": term_type,
        "target_start_date": "2026-07-06",
        "reason": reason,
        "hiring_manager_employee_id": HIRING_MANAGER,
        "salary_min": salary_min,
        "salary_max": salary_max,
    }


def test_hr_and_director_see_the_requisitions_board(seeded: MigratedDb) -> None:
    with web_client(seeded) as client:
        login(client, DIRECTOR)
        director_page = client.get("/hr/requisitions?lang=en")
        assert director_page.status_code == 200, director_page.text
        assert "Hiring requisitions" in director_page.text
        assert 'id="requisitions-list"' in director_page.text
        create_page = client.get("/hr/requisitions?view=create&lang=en")
        assert 'data-testid="requisition-step1"' in create_page.text
        assert re.search(
            r'<a[^>]+href="/hr/requisitions"[^>]+aria-current="page"', director_page.text
        )

        csrf = csrf_token(client)
        enabled = client.post(
            f"/demo/toggle-user/{user_id(HR)}",
            data={
                "_csrf": csrf,
                "_idempotency_key": "hiring-ui-enable-hr-0001",
                "active": "true",
                "reason": "T17 access check",
            },
            follow_redirects=False,
        )
        assert enabled.status_code == 303, enabled.text
        login(client, HR)
        hr_page = client.get("/hr/requisitions?lang=en")
    assert hr_page.status_code == 200
    assert "Hiring requisitions" in hr_page.text


@pytest.mark.parametrize("index", [EMPLOYEE, MANAGER])
def test_employee_and_manager_are_forbidden(seeded: MigratedDb, index: int) -> None:
    with web_client(seeded) as client:
        login(client, index)
        csrf = csrf_token(client)
        page = client.get("/hr/requisitions?lang=en")
        post = client.post(
            "/hr/requisitions",
            data=_form(csrf, step="1"),
            follow_redirects=False,
        )
        cabinet = client.get("/me?lang=en")
    assert page.status_code == 403
    assert post.status_code == 403
    assert 'href="/hr/requisitions"' not in cabinet.text


def test_fragments_return_partials_and_unknown_fragment_is_422(seeded: MigratedDb) -> None:
    with web_client(seeded) as client:
        login(client, DIRECTOR)
        listing = client.get("/hr/requisitions?fragment=requisitions.list&lang=en")
        form = client.get("/hr/requisitions?fragment=requisitions.form&lang=en")
        unknown = client.get("/hr/requisitions?fragment=requisitions.unknown&lang=en")
    assert listing.status_code == 200, listing.text
    assert "<!doctype html>" not in listing.text.lower()
    assert 'id="requisitions-list"' in listing.text
    assert "Document Specialist (fixed-term, 6 months)" in listing.text
    assert form.status_code == 200, form.text
    assert "<!doctype html>" not in form.text.lower()
    assert 'data-testid="requisition-step1"' in form.text
    assert unknown.status_code == 422


def test_two_step_wizard_creates_one_requisition_and_replays(seeded: MigratedDb) -> None:
    with web_client(seeded) as client:
        login(client, DIRECTOR)
        csrf = csrf_token(client)
        page = client.get("/hr/requisitions?lang=en")
        assert page.status_code == 200
        assert 'data-testid="requisition-step2"' not in page.text

        step_one = client.post(
            "/hr/requisitions",
            data=_form(csrf, step="1"),
            headers={"HX-Request": "true"},
            follow_redirects=False,
        )
        assert step_one.status_code == 200, step_one.text
        assert 'data-testid="requisition-step2"' in step_one.text
        assert "Backend Developer" in step_one.text
        assert "Technology" in step_one.text
        match = re.search(r'name="_idempotency_key" value="([^"]+)"', step_one.text)
        assert match is not None
        key = match.group(1)
        assert len(key) >= 8

        payload = _form(csrf, key=key, salary_min="13000.00", salary_max="15500.00")
        created = client.post("/hr/requisitions", data=payload, follow_redirects=False)
        assert created.status_code == 303, created.text
        assert created.headers["location"] == "/hr/requisitions?flash=requisition_created"

        replay = client.post("/hr/requisitions", data=payload, follow_redirects=False)
        assert replay.status_code == 303, replay.text

        redirected = client.get(created.headers["location"] + "&lang=en")
        assert redirected.status_code == 200
        for lang, expected in (
            ("en", "The hiring requisition was created."),
            ("ro", "Solicitarea de angajare a fost creată."),
            ("ru", "Заявка на подбор создана."),
        ):
            localized = client.get(f"/hr/requisitions?flash=requisition_created&lang={lang}")
            assert localized.status_code == 200
            assert expected in localized.text
        assert "Backend Developer" in redirected.text

    assert (
        count(
            seeded.engine,
            "SELECT count(*) FROM requisitions WHERE title = :title",
            title="Backend Developer",
        )
        == 1
    )
    requisition_id = scalar(
        seeded.engine,
        "SELECT id FROM requisitions WHERE title = :title",
        title="Backend Developer",
    )
    assert (
        count(
            seeded.engine,
            "SELECT count(*) FROM events WHERE event_type = 'requisition.opened' "
            "AND aggregate_id = :id",
            id=requisition_id,
        )
        == 1
    )
    assert (
        count(
            seeded.engine,
            "SELECT count(*) FROM audit_logs WHERE action = 'requisition.create' "
            "AND entity_id = :id",
            id=requisition_id,
        )
        == 1
    )


def test_same_key_with_a_different_payload_is_a_conflict(seeded: MigratedDb) -> None:
    with web_client(seeded) as client:
        login(client, DIRECTOR)
        csrf = csrf_token(client)
        first = client.post(
            "/hr/requisitions",
            data=_form(csrf, key="hiring-ui-conflict-key-0001"),
            follow_redirects=False,
        )
        assert first.status_code == 303, first.text
        conflicting = client.post(
            "/hr/requisitions",
            data=_form(csrf, key="hiring-ui-conflict-key-0001", title="Backend Developer II"),
            follow_redirects=False,
        )
        assert conflicting.status_code == 409, conflicting.text
        assert "could not be created" in conflicting.text
    assert (
        count(
            seeded.engine,
            "SELECT count(*) FROM requisitions WHERE title LIKE 'Backend Developer%'",
        )
        == 1
    )


@pytest.mark.parametrize("headcount", ["0", "11", "many"])
def test_headcount_outside_the_range_is_rejected(seeded: MigratedDb, headcount: str) -> None:
    with web_client(seeded) as client:
        login(client, DIRECTOR)
        csrf = csrf_token(client)
        response = client.post(
            "/hr/requisitions",
            data=_form(csrf, step="1", headcount=headcount),
            headers={"HX-Request": "true"},
            follow_redirects=False,
        )
    assert response.status_code == 422, response.text
    assert "Headcount must be between 1 and 10." in response.text
    assert (
        count(
            seeded.engine,
            "SELECT count(*) FROM requisitions WHERE title = :title",
            title="Backend Developer",
        )
        == 0
    )


def test_unknown_term_type_and_long_reason_are_rejected(seeded: MigratedDb) -> None:
    with web_client(seeded) as client:
        login(client, DIRECTOR)
        csrf = csrf_token(client)
        bad_term = client.post(
            "/hr/requisitions",
            data=_form(csrf, step="1", term_type="bogus"),
            headers={"HX-Request": "true"},
            follow_redirects=False,
        )
        assert bad_term.status_code == 422
        assert "Select an employment term." in bad_term.text

        long_reason = client.post(
            "/hr/requisitions",
            data=_form(csrf, reason="x" * 2001),
            headers={"HX-Request": "true"},
            follow_redirects=False,
        )
        assert long_reason.status_code == 422
        assert "reason between 10 and 2000 characters" in long_reason.text
    assert count(seeded.engine, "SELECT count(*) FROM requisitions") == 1


def test_inverted_salary_range_is_rejected(seeded: MigratedDb) -> None:
    with web_client(seeded) as client:
        login(client, DIRECTOR)
        csrf = csrf_token(client)
        response = client.post(
            "/hr/requisitions",
            data=_form(csrf, salary_min="20000.00", salary_max="10000.00"),
            headers={"HX-Request": "true"},
            follow_redirects=False,
        )
    assert response.status_code == 422, response.text
    assert "minimum cannot exceed the maximum" in response.text
    assert count(seeded.engine, "SELECT count(*) FROM requisitions") == 1


def test_csrf_is_required_on_every_mutation(seeded: MigratedDb) -> None:
    with web_client(seeded) as client:
        login(client, DIRECTOR)
        step_one = client.post(
            "/hr/requisitions",
            data={**_form("", step="1")},
            follow_redirects=False,
        )
        step_two = client.post(
            "/hr/requisitions",
            data={**_form("")},
            follow_redirects=False,
        )
    assert step_one.status_code == 403
    assert step_two.status_code == 403
    assert "csrf" in step_one.text.lower()
    assert count(seeded.engine, "SELECT count(*) FROM requisitions") == 1


def test_empty_state_and_locales_render(seeded: MigratedDb) -> None:
    for lang, expected in (
        ("en", "Hiring requisitions"),
        ("ro", "Solicitări de angajare"),
        ("ru", "Заявки на подбор"),
    ):
        with web_client(seeded) as client:
            login(client, DIRECTOR)
            page = client.get(f"/hr/requisitions?lang={lang}")
        assert page.status_code == 200, page.text
        assert page.headers["content-language"] == lang
        assert expected in page.text
        assert "hiring." not in page.text

    with web_client(seeded) as client:
        login(client, DIRECTOR)
        with seeded.engine.begin() as connection:
            connection.execute(text("TRUNCATE requisitions CASCADE"))
        empty = client.get("/hr/requisitions?lang=en")
    assert empty.status_code == 200
    assert "No hiring requisitions yet" in empty.text
    assert "Create requisition" in empty.text


def test_seeded_row_shows_names_age_and_candidate_count(seeded: MigratedDb) -> None:
    with web_client(seeded) as client:
        login(client, DIRECTOR)
        page = client.get("/hr/requisitions?lang=en")
    assert page.status_code == 200
    row = re.search(r'<tr data-testid="requisition-row-1">(.*?)</tr>', page.text, re.DOTALL)
    assert row is not None
    cells = row.group(1)
    assert "Document Specialist (fixed-term, 6 months)" in cells
    assert "Document Services" in cells
    assert "Fixed-term" in cells
    assert "Open" in cells
    assert ">27<" in cells
    assert ">3<" in cells


def test_requisitions_api_response_keys_are_unchanged(seeded: MigratedDb) -> None:
    with web_client(seeded) as client:
        login(client, DIRECTOR)
        response = client.get("/api/v1/hr/requisitions")
    assert response.status_code == 200, response.text
    body = response.json()
    assert set(body) == {"items", "meta"}
    assert body["items"]
    assert set(body["items"][0]) == API_ITEM_KEYS
    assert "options" not in body
