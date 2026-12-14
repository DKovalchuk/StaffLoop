"""Hiring candidates UI (T17 P08b slice B1): board, status filters, scorecard state, i18n."""

from __future__ import annotations

import re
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
DEMO_INSTANT = datetime(2026, 6, 15, 9, 0, tzinfo=LOCAL)
DIRECTOR = 1
HR = 2
REQUISITION = "18000000-0000-4000-8000-000000000001"
CANDIDATE_ONE = "19000000-0000-4000-8000-000000000001"
CANDIDATE_TWO = "19000000-0000-4000-8000-000000000002"
CANDIDATE_THREE = "19000000-0000-4000-8000-000000000003"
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


def count(engine: object, sql: str, **params: object) -> int:
    with engine.connect() as connection:  # type: ignore[attr-defined]
        return int(connection.execute(text(sql), params).scalar_one())


def scalar(engine: object, sql: str, **params: object) -> object:
    with engine.connect() as connection:  # type: ignore[attr-defined]
        return connection.execute(text(sql), params).scalar_one()


def _form(
    csrf: str,
    *,
    first_name: str = "Elena",
    last_name: str = "Rusu",
    email: str = "elena.rusu@example.invalid",
    source: str = "referral",
    requisition_id: str = REQUISITION,
    phone: str = "",
    key: str = "hiring-ui-candidate-0001",
) -> dict[str, str]:
    return {
        "_csrf": csrf,
        "_idempotency_key": key,
        "first_name": first_name,
        "last_name": last_name,
        "email": email,
        "source": source,
        "requisition_id": requisition_id,
        "phone": phone,
    }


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


def test_candidate_create_adds_a_card_to_the_applied_column(seeded: MigratedDb) -> None:
    with web_client(seeded) as client:
        login(client, DIRECTOR)
        csrf = csrf_token(client)
        created = client.post(
            "/hr/candidates",
            data=_form(csrf),
            follow_redirects=False,
        )
        assert created.status_code == 303, created.text
        assert created.headers["location"] == "/hr/candidates?flash=candidate_created"
        board = client.get(created.headers["location"] + "&lang=en")
    assert board.status_code == 200
    assert "The candidate was created." in board.text
    assert "Elena Rusu" in column(board.text, "applied")
    assert (
        count(
            seeded.engine,
            "SELECT count(*) FROM candidates WHERE email = :email",
            email="elena.rusu@example.invalid",
        )
        == 1
    )
    candidate_id = scalar(
        seeded.engine,
        "SELECT id FROM candidates WHERE email = :email",
        email="elena.rusu@example.invalid",
    )
    assert (
        count(
            seeded.engine,
            "SELECT count(*) FROM audit_logs WHERE action = 'candidate.create' AND entity_id = :id",
            id=candidate_id,
        )
        == 1
    )
    assert (
        count(
            seeded.engine,
            "SELECT count(*) FROM events WHERE event_type = 'candidate.applied' "
            "AND aggregate_id = :id",
            id=candidate_id,
        )
        == 1
    )


def test_candidate_create_replays_the_same_idempotency_key(seeded: MigratedDb) -> None:
    with web_client(seeded) as client:
        login(client, DIRECTOR)
        csrf = csrf_token(client)
        payload = _form(csrf, key="hiring-ui-candidate-replay-0001")
        first = client.post("/hr/candidates", data=payload, follow_redirects=False)
        replay = client.post("/hr/candidates", data=payload, follow_redirects=False)
    assert first.status_code == 303
    assert replay.status_code == 303
    assert (
        count(
            seeded.engine,
            "SELECT count(*) FROM candidates WHERE email = :email",
            email="elena.rusu@example.invalid",
        )
        == 1
    )


def test_candidate_create_validates_input_and_csrf(seeded: MigratedDb) -> None:
    with web_client(seeded) as client:
        login(client, DIRECTOR)
        csrf = csrf_token(client)
        invalid = client.post(
            "/hr/candidates",
            data=_form(
                csrf,
                first_name="",
                last_name="",
                email="not-an-email",
                source="bogus",
                phone="1" * 33,
            ),
            follow_redirects=False,
        )
        assert invalid.status_code == 422, invalid.text
        assert "Enter a first name up to 100 characters." in invalid.text
        assert "Enter a valid email address." in invalid.text
        assert "Select a source." in invalid.text
        assert "The phone number is too long." in invalid.text

        no_csrf = client.post("/hr/candidates", data=_form(""), follow_redirects=False)
        assert no_csrf.status_code == 403
        assert "csrf" in no_csrf.text.lower()

        with seeded.engine.begin() as connection:
            connection.execute(
                text("UPDATE requisitions SET closed_at = :closed WHERE id = :id"),
                {"closed": DEMO_INSTANT, "id": REQUISITION},
            )
        closed = client.post(
            "/hr/candidates",
            data=_form(csrf, key="hiring-ui-candidate-closed-0001"),
            follow_redirects=False,
        )
        assert closed.status_code == 422
        assert "Select an open requisition." in closed.text
    assert (
        count(
            seeded.engine,
            "SELECT count(*) FROM candidates WHERE email = :email",
            email="elena.rusu@example.invalid",
        )
        == 0
    )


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
    assert page.text.count("New candidate") == 1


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


def test_profile_panel_shows_the_seeded_manual_profile(seeded: MigratedDb) -> None:
    with web_client(seeded) as client:
        login(client, DIRECTOR)
        page = client.get(f"/hr/candidates?candidate_id={CANDIDATE_ONE}&lang=en")
    assert page.status_code == 200, page.text
    assert 'data-testid="candidate-profile"' in page.text
    assert "Alexandru Ursu" in page.text
    assert "Four years of dossier preparation" in page.text
    assert "Manual profile — no source citations." in page.text
    assert "CV parsing is unavailable offline." in page.text
    assert 'data-testid="manual-profile-form"' not in page.text
    assert "The profile is locked at this stage." in page.text


def test_cited_profile_renders_the_page_chip(seeded: MigratedDb) -> None:
    with web_client(seeded) as client:
        login(client, DIRECTOR)
        csrf = csrf_token(client)
        created = client.post(
            "/api/v1/hr/candidates",
            json={
                "requisition_id": REQUISITION,
                "first_name": "Cited",
                "last_name": "Candidate",
                "email": "cited.candidate@example.invalid",
                "source": "referral",
                "locale": "en",
                "profile": {
                    "summary": "Cited summary",
                    "skills": ["dossier preparation"],
                    "experience": [],
                    "education": [],
                    "languages": [],
                    "citations": [
                        {
                            "field": "skills",
                            "quote": "dossier preparation",
                            "page": 2,
                            "confidence": 0.9,
                        }
                    ],
                },
            },
            headers={
                "X-CSRF-Token": csrf,
                "Idempotency-Key": "hiring-ui-cited-candidate-0001",
            },
        )
        assert created.status_code == 201, created.text
        page = client.get(f"/hr/candidates?candidate_id={created.json()['id']}&lang=en")
    assert page.status_code == 200
    assert "Cited summary" in page.text
    assert "dossier preparation" in page.text
    assert "p.2" in page.text
    assert "Manual profile" not in page.text


def test_manual_profile_saves_and_is_marked_manual(seeded: MigratedDb) -> None:
    with web_client(seeded) as client:
        login(client, DIRECTOR)
        csrf = csrf_token(client)
        response = client.post(
            f"/hr/candidates/{CANDIDATE_TWO}/profile",
            data={
                "_csrf": csrf,
                "_idempotency_key": "hiring-ui-manual-profile-0001",
                "current_role": "Senior document specialist",
                "years": "6",
                "skills": "dossier preparation, client communication",
                "notes": "Manual profile entered by HR.",
            },
            follow_redirects=False,
        )
        assert response.status_code == 303, response.text
        assert "candidate_id=" + CANDIDATE_TWO in response.headers["location"]
        page = client.get(response.headers["location"] + "&lang=en")
    assert page.status_code == 200
    assert "The CV profile was saved." in page.text
    assert "Senior document specialist" in page.text
    assert "dossier preparation" in page.text
    assert "Manual profile — no source citations." in page.text
    assert (
        count(
            seeded.engine,
            "SELECT count(*) FROM audit_logs WHERE action = 'candidate.profile.manual'",
        )
        == 1
    )
    with seeded.engine.connect() as connection:
        stored = connection.execute(
            text("SELECT cv_parsed FROM candidates WHERE id = :id"),
            {"id": CANDIDATE_TWO},
        ).scalar_one()
    assert stored is not None
    assert stored["summary"] == "Manual profile entered by HR."


def test_manual_profile_validation_and_csrf(seeded: MigratedDb) -> None:
    with web_client(seeded) as client:
        login(client, DIRECTOR)
        csrf = csrf_token(client)
        invalid = client.post(
            f"/hr/candidates/{CANDIDATE_TWO}/profile",
            data={
                "_csrf": csrf,
                "_idempotency_key": "hiring-ui-manual-invalid-0001",
                "current_role": "",
                "years": "not-a-number",
                "skills": "",
                "notes": "x" * 3001,
            },
            follow_redirects=False,
        )
        assert invalid.status_code == 422, invalid.text
        assert "Enter the current role up to 200 characters." in invalid.text
        assert "Enter years of experience between 0 and 60." in invalid.text
        assert "Enter between 1 and 20 skills" in invalid.text
        assert "Enter notes between 1 and 3000 characters." in invalid.text

        no_csrf = client.post(
            f"/hr/candidates/{CANDIDATE_TWO}/profile",
            data={
                "current_role": "Role",
                "years": "1",
                "skills": "one",
                "notes": "notes",
            },
            follow_redirects=False,
        )
        assert no_csrf.status_code == 403
        assert "csrf" in no_csrf.text.lower()


def test_parse_cv_route_attaches_a_degraded_profile(seeded: MigratedDb) -> None:
    with web_client(seeded) as client:
        login(client, DIRECTOR)
        csrf = csrf_token(client)
        response = client.post(
            f"/hr/candidates/{CANDIDATE_TWO}/parse-cv",
            data={"_csrf": csrf, "_idempotency_key": "hiring-ui-parse-cv-0001"},
            follow_redirects=False,
        )
        assert response.status_code == 303, response.text
        page = client.get(response.headers["location"] + "&lang=en")
    assert page.status_code == 200
    assert "The parser returned a degraded profile; complete it manually." in page.text
    assert "Manual profile — no source citations." in page.text


def test_manual_profile_replays_and_reports_stage_conflicts(seeded: MigratedDb) -> None:
    payload = {
        "current_role": "Senior document specialist",
        "years": "6",
        "skills": "dossier preparation",
        "notes": "Manual profile entered by HR.",
    }
    with web_client(seeded) as client:
        login(client, DIRECTOR)
        csrf = csrf_token(client)
        first = client.post(
            f"/hr/candidates/{CANDIDATE_TWO}/profile",
            data={
                "_csrf": csrf,
                "_idempotency_key": "hiring-ui-manual-replay-0001",
                **payload,
            },
            follow_redirects=False,
        )
        replay = client.post(
            f"/hr/candidates/{CANDIDATE_TWO}/profile",
            data={
                "_csrf": csrf,
                "_idempotency_key": "hiring-ui-manual-replay-0001",
                **payload,
            },
            follow_redirects=False,
        )
        bad_key = client.post(
            f"/hr/candidates/{CANDIDATE_TWO}/profile",
            data={"_csrf": csrf, "_idempotency_key": "short", **payload},
            follow_redirects=False,
        )
        locked = client.post(
            f"/hr/candidates/{CANDIDATE_ONE}/profile",
            data={
                "_csrf": csrf,
                "_idempotency_key": "hiring-ui-manual-locked-0001",
                **payload,
            },
            follow_redirects=False,
        )
    assert first.status_code == 303
    assert replay.status_code == 303
    assert bad_key.status_code == 400
    assert locked.status_code == 409
    assert "The CV profile could not be saved." in locked.text
    assert (
        count(
            seeded.engine,
            "SELECT count(*) FROM audit_logs WHERE action = 'candidate.profile.manual'",
        )
        == 1
    )


def test_parse_cv_rejects_invalid_keys_and_stage_conflicts(seeded: MigratedDb) -> None:
    with web_client(seeded) as client:
        login(client, DIRECTOR)
        csrf = csrf_token(client)
        bad_key = client.post(
            f"/hr/candidates/{CANDIDATE_TWO}/parse-cv",
            data={"_csrf": csrf, "_idempotency_key": "short"},
            follow_redirects=False,
        )
        unknown = client.post(
            f"/hr/candidates/{uuid4()}/parse-cv",
            data={"_csrf": csrf, "_idempotency_key": "hiring-ui-parse-unknown-0001"},
            follow_redirects=False,
        )
        rejected = client.post(
            f"/hr/candidates/{CANDIDATE_THREE}/parse-cv",
            data={"_csrf": csrf, "_idempotency_key": "hiring-ui-parse-rejected-0001"},
            follow_redirects=False,
        )
    assert bad_key.status_code == 400
    assert unknown.status_code == 404
    assert rejected.status_code == 409


def test_profile_unknown_candidate_is_404_and_non_hr_is_forbidden(
    seeded: MigratedDb,
) -> None:
    with web_client(seeded) as client:
        login(client, DIRECTOR)
        csrf = csrf_token(client)
        unknown = client.get(f"/hr/candidates?candidate_id={uuid4()}&lang=en")
        missing = client.post(
            f"/hr/candidates/{uuid4()}/profile",
            data={
                "_csrf": csrf,
                "_idempotency_key": "hiring-ui-manual-missing-0001",
                "current_role": "Role",
                "years": "1",
                "skills": "one",
                "notes": "notes",
            },
            follow_redirects=False,
        )
        login(client, EMPLOYEE)
        denied_page = client.get(f"/hr/candidates?candidate_id={CANDIDATE_ONE}&lang=en")
        denied_post = client.post(
            f"/hr/candidates/{CANDIDATE_ONE}/profile",
            data={"current_role": "Role", "years": "1", "skills": "one", "notes": "notes"},
            follow_redirects=False,
        )
    assert unknown.status_code == 404
    assert missing.status_code == 404
    assert denied_page.status_code == 404
    assert denied_post.status_code == 403


def test_profile_panel_renders_in_all_locales(seeded: MigratedDb) -> None:
    for lang, expected in (
        ("en", "CV profile"),
        ("ro", "Profil CV"),
        ("ru", "CV-профиль"),
    ):
        with web_client(seeded) as client:
            login(client, DIRECTOR)
            page = client.get(f"/hr/candidates?candidate_id={CANDIDATE_ONE}&lang={lang}")
        assert page.status_code == 200, page.text
        assert page.headers["content-language"] == lang
        assert expected in page.text
        assert "hiring." not in page.text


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
