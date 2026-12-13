"""Hiring candidates UI (T17 P08b slice B1): board, status filters, scorecard state, i18n."""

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
STATUSES = (
    "applied",
    "screening",
    "interview",
    "decision",
    "offer_sent",
    "offer_accepted",
    "hired",
    "rejected",
)
API_ITEM_KEYS = {
    "id",
    "requisition_id",
    "first_name",
    "last_name",
    "email",
    "phone",
    "status",
    "profile",
    "interview_context",
    "applied_at",
    "created_at",
    "version",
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
    assert client.get("/me?lang=en").status_code == 200


def csrf_token(client: TestClient) -> str:
    response = client.get("/api/v1/me")
    assert response.status_code == 200, response.text
    return str(response.json()["csrf_token"])


def column(body: str, status: str) -> str:
    match = re.search(
        rf'<section[^>]+data-testid="candidate-column-{status}"[^>]*>(.*?)</section>',
        body,
        re.DOTALL,
    )
    assert match is not None, f"column {status} is missing"
    return match.group(1)


def test_hr_and_director_see_the_candidate_board(seeded: MigratedDb) -> None:
    with web_client(seeded) as client:
        login(client, DIRECTOR)
        page = client.get("/hr/candidates?lang=en")
        assert page.status_code == 200, page.text
        assert "Candidate pipeline" in page.text
        assert 'id="candidates-board"' in page.text
        assert re.search(r'<a[^>]+href="/hr/candidates"[^>]+aria-current="page"', page.text)

        csrf = csrf_token(client)
        enabled = client.post(
            f"/demo/toggle-user/{user_id(HR)}",
            data={
                "_csrf": csrf,
                "_idempotency_key": "hiring-candidates-enable-hr-0001",
                "active": "true",
                "reason": "T17 P08b access check",
            },
            follow_redirects=False,
        )
        assert enabled.status_code == 303, enabled.text
        login(client, HR)
        hr_page = client.get("/hr/candidates?lang=en")
    assert hr_page.status_code == 200
    assert "Candidate pipeline" in hr_page.text


@pytest.mark.parametrize("index", [EMPLOYEE, MANAGER])
def test_employee_and_manager_are_forbidden(seeded: MigratedDb, index: int) -> None:
    with web_client(seeded) as client:
        login(client, index)
        page = client.get("/hr/candidates?lang=en")
        cabinet = client.get("/me?lang=en")
    assert page.status_code == 403
    assert 'href="/hr/candidates"' not in cabinet.text


def test_cards_render_in_their_columns_and_the_rejected_tray(seeded: MigratedDb) -> None:
    with web_client(seeded) as client:
        login(client, DIRECTOR)
        page = client.get("/hr/candidates?lang=en")
    assert page.status_code == 200
    assert "Alexandru Ursu" in column(page.text, "interview")
    assert "Diana Popa" in column(page.text, "screening")
    assert "Mihai Gavril" in column(page.text, "rejected")
    assert "Alexandru Ursu" not in column(page.text, "applied")
    assert "Diana Popa" not in column(page.text, "interview")
    assert "Mihai Gavril" not in column(page.text, "hired")


def test_status_filter_narrows_the_board(seeded: MigratedDb) -> None:
    with web_client(seeded) as client:
        login(client, DIRECTOR)
        screening = client.get("/hr/candidates?status=screening&lang=en")
        rejected = client.get("/hr/candidates?status=rejected&lang=en")
        unknown = client.get("/hr/candidates?status=bogus&lang=en")
    assert screening.status_code == 200, screening.text
    assert "Diana Popa" in screening.text
    assert "Alexandru Ursu" not in screening.text
    assert 'data-testid="candidate-column-interview"' not in screening.text
    assert rejected.status_code == 200
    assert "Mihai Gavril" in rejected.text
    assert "Alexandru Ursu" not in rejected.text
    assert 'data-testid="candidate-column-screening"' not in rejected.text
    assert unknown.status_code == 422


def test_column_counters_match_the_seed(seeded: MigratedDb) -> None:
    with web_client(seeded) as client:
        login(client, DIRECTOR)
        page = client.get("/hr/candidates?lang=en")
    assert page.status_code == 200
    expected = {
        "applied": "0",
        "screening": "1",
        "interview": "1",
        "decision": "0",
        "offer_sent": "0",
        "offer_accepted": "0",
        "hired": "0",
        "rejected": "1",
    }
    for status, count in expected.items():
        match = re.search(rf'data-testid="candidate-count-{status}"[^>]*>\s*(\d+)\s*<', page.text)
        assert match is not None, f"counter {status} is missing"
        assert match.group(1) == count


def test_scorecard_state_is_sealed_and_does_not_leak_content(seeded: MigratedDb) -> None:
    with web_client(seeded) as client:
        login(client, DIRECTOR)
        page = client.get("/hr/candidates?lang=en")
        assert page.status_code == 200
        assert "1/2 sealed" in column(page.text, "interview")
        assert "Strong dossier accuracy" not in page.text
        assert "dossier_accuracy" not in page.text

        with seeded.engine.begin() as connection:
            connection.execute(text("DELETE FROM scorecards"))
        open_page = client.get("/hr/candidates?lang=en")
    assert open_page.status_code == 200
    assert "0/2" in column(open_page.text, "interview")
    assert "sealed" not in column(open_page.text, "interview")
    assert "No interview yet" in column(open_page.text, "screening")


def test_closed_requisition_card_is_read_only_with_a_reason(seeded: MigratedDb) -> None:
    with web_client(seeded) as client:
        login(client, DIRECTOR)
        with seeded.engine.begin() as connection:
            connection.execute(
                text("UPDATE requisitions SET closed_at = :closed WHERE code = 'VAC-2026-001'"),
                {"closed": DEMO_INSTANT},
            )
        page = client.get("/hr/candidates?lang=en")
    assert page.status_code == 200
    assert "Requisition closed" in column(page.text, "interview")
    assert "read-only" in column(page.text, "interview")
    assert "Alexandru Ursu" in column(page.text, "interview")


def test_empty_board_renders_one_placeholder_per_column(seeded: MigratedDb) -> None:
    with web_client(seeded) as client:
        login(client, DIRECTOR)
        with seeded.engine.begin() as connection:
            connection.execute(text("TRUNCATE candidates CASCADE"))
        page = client.get("/hr/candidates?lang=en")
    assert page.status_code == 200
    for status in STATUSES:
        assert f'data-testid="candidate-column-{status}"' in page.text
    assert page.text.count("No candidates") == 8


def test_board_renders_in_all_locales(seeded: MigratedDb) -> None:
    expected = {
        "en": "Candidate pipeline",
        "ro": "Pâlnia candidaților",
        "ru": "Воронка кандидатов",
    }
    for lang, title in expected.items():
        with web_client(seeded) as client:
            login(client, DIRECTOR)
            page = client.get(f"/hr/candidates?lang={lang}")
        assert page.status_code == 200, page.text
        assert page.headers["content-language"] == lang
        assert title in page.text
        assert "hiring." not in page.text
        assert "status.candidate." not in page.text


def test_board_fragment_and_unknown_fragment(seeded: MigratedDb) -> None:
    with web_client(seeded) as client:
        login(client, DIRECTOR)
        partial = client.get("/hr/candidates?fragment=candidates.board&lang=en")
        unknown = client.get("/hr/candidates?fragment=candidates.unknown&lang=en")
    assert partial.status_code == 200, partial.text
    assert "<!doctype html>" not in partial.text.lower()
    assert 'id="candidates-board"' in partial.text
    assert "Alexandru Ursu" in partial.text
    assert unknown.status_code == 422


def test_candidates_api_response_keys_are_unchanged(seeded: MigratedDb) -> None:
    with web_client(seeded) as client:
        login(client, DIRECTOR)
        response = client.get("/api/v1/hr/candidates")
    assert response.status_code == 200, response.text
    body = response.json()
    assert set(body) == {"items", "meta"}
    assert body["items"]
    assert set(body["items"][0]) == API_ITEM_KEYS
    assert "counts" not in body
    assert "board" not in body
