"""Hiring interviews UI (T17 slice D1): F-11 slots, create, state and i18n."""

from __future__ import annotations

import html
import json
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
EMPLOYEE = 3
INTERVIEWER_ONE = "06000000-0000-4000-8000-000000000004"
INTERVIEWER_TWO = "06000000-0000-4000-8000-000000000005"
CANDIDATE_ONE = "19000000-0000-4000-8000-000000000001"
CANDIDATE_TWO = "19000000-0000-4000-8000-000000000002"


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


def _propose(
    client: TestClient,
    csrf: str,
    *,
    candidate_id: str = CANDIDATE_TWO,
    interviewers: tuple[str, ...] = (INTERVIEWER_ONE, INTERVIEWER_TWO),
    mode: str = "video",
    key: str = "",
) -> object:
    data: dict[str, object] = {
        "_csrf": csrf,
        "interviewer_employee_ids": list(interviewers),
        "mode": mode,
    }
    if key:
        data["_idempotency_key"] = key
    return client.post(
        f"/hr/candidates/{candidate_id}/interview/slots",
        data=data,
        follow_redirects=False,
    )


def test_existing_interview_shows_state_without_scorecard_content(
    seeded: MigratedDb,
) -> None:
    with web_client(seeded) as client:
        login(client, DIRECTOR)
        page = client.get(f"/hr/candidates?candidate_id={CANDIDATE_ONE}&lang=en")
    assert page.status_code == 200, page.text
    assert 'data-testid="interview-panel"' in page.text
    assert "Scheduled" in page.text
    assert "Video" in page.text
    assert "1/2 sealed" in page.text
    assert "Strong dossier accuracy" not in page.text
    assert "dossier_accuracy" not in page.text


def test_propose_slots_renders_three_ranked_radio_cards(seeded: MigratedDb) -> None:
    with web_client(seeded) as client:
        login(client, DIRECTOR)
        csrf = csrf_token(client)
        page = _propose(client, csrf)
    assert page.status_code == 200, page.text
    assert 'data-testid="interview-create-form"' in page.text
    assert page.text.count('name="selected_slot_index"') == 3
    assert 'name="slots"' in page.text


def test_create_interview_moves_the_candidate_to_interview(seeded: MigratedDb) -> None:
    with web_client(seeded) as client:
        login(client, DIRECTOR)
        csrf = csrf_token(client)
        page = _propose(client, csrf)
        assert page.status_code == 200, page.text
        match = re.search(r'name="slots" value="([^"]+)"', page.text)
        assert match is not None
        slots = html.unescape(match.group(1))
        created = client.post(
            f"/hr/candidates/{CANDIDATE_TWO}/interview",
            data={
                "_csrf": csrf,
                "_idempotency_key": "hiring-ui-interview-create-0001",
                "interviewer_employee_ids": [INTERVIEWER_ONE, INTERVIEWER_TWO],
                "mode": "video",
                "selected_slot_index": "0",
                "slots": slots,
            },
            follow_redirects=False,
        )
        assert created.status_code == 303, created.text
        assert "flash=interview_created" in created.headers["location"]
        panel = client.get(created.headers["location"] + "&lang=en")
    assert panel.status_code == 200
    assert "The interview is scheduled." in panel.text
    assert "Scheduled" in panel.text
    assert "0/2" in panel.text
    assert (
        count(
            seeded.engine,
            "SELECT count(*) FROM interviews WHERE candidate_id = :id",
            id=CANDIDATE_TWO,
        )
        == 1
    )
    assert (
        count(
            seeded.engine,
            "SELECT count(*) FROM candidates WHERE id = :id AND status = 'interview'",
            id=CANDIDATE_TWO,
        )
        == 1
    )


@pytest.mark.parametrize(
    "interviewers",
    [
        (INTERVIEWER_ONE,),
        (
            INTERVIEWER_ONE,
            INTERVIEWER_TWO,
            "06000000-0000-4000-8000-000000000006",
            "06000000-0000-4000-8000-000000000007",
        ),
    ],
)
def test_invalid_interviewer_count_is_rejected(
    seeded: MigratedDb, interviewers: tuple[str, ...]
) -> None:
    with web_client(seeded) as client:
        login(client, DIRECTOR)
        csrf = csrf_token(client)
        page = _propose(client, csrf, interviewers=interviewers)
    assert page.status_code == 422, page.text
    assert "Choose 2 to 3 interviewers." in page.text


def test_interview_requires_csrf_and_known_candidate(seeded: MigratedDb) -> None:
    with web_client(seeded) as client:
        login(client, DIRECTOR)
        no_csrf = client.post(
            f"/hr/candidates/{CANDIDATE_TWO}/interview/slots",
            data={"interviewer_employee_ids": [INTERVIEWER_ONE, INTERVIEWER_TWO], "mode": "video"},
            follow_redirects=False,
        )
        assert no_csrf.status_code == 403
        assert "csrf" in no_csrf.text.lower()
        login(client, EMPLOYEE)
        denied = client.get(f"/hr/candidates?candidate_id={CANDIDATE_TWO}&lang=en")
    # D-57: a non-HR user without an assignment gets the scoped 404, not the board 403.
    assert denied.status_code == 404


def test_propose_rejects_unknown_mode_and_candidate(seeded: MigratedDb) -> None:
    with web_client(seeded) as client:
        login(client, DIRECTOR)
        csrf = csrf_token(client)
        bad_mode = _propose(client, csrf, mode="phone")
        unknown = client.post(
            f"/hr/candidates/{CANDIDATE_TWO[:-1]}0/interview/slots",
            data={
                "_csrf": csrf,
                "interviewer_employee_ids": [INTERVIEWER_ONE, INTERVIEWER_TWO],
                "mode": "video",
            },
            follow_redirects=False,
        )
    assert bad_mode.status_code == 422
    assert "Select the interview mode." in bad_mode.text
    assert unknown.status_code == 404


def test_create_rejects_bad_slots_index_key_and_existing_interview(
    seeded: MigratedDb,
) -> None:
    with web_client(seeded) as client:
        login(client, DIRECTOR)
        csrf = csrf_token(client)
        page = _propose(client, csrf)
        assert page.status_code == 200
        match = re.search(r'name="slots" value="([^"]+)"', page.text)
        assert match is not None
        slots = html.unescape(match.group(1))
        base = {
            "_csrf": csrf,
            "_idempotency_key": "hiring-ui-interview-edge-0001",
            "interviewer_employee_ids": [INTERVIEWER_ONE, INTERVIEWER_TWO],
            "mode": "video",
            "selected_slot_index": "0",
        }
        bad_json = client.post(
            f"/hr/candidates/{CANDIDATE_TWO}/interview",
            data={**base, "slots": "not-json"},
            follow_redirects=False,
        )
        bad_index = client.post(
            f"/hr/candidates/{CANDIDATE_TWO}/interview",
            data={**base, "selected_slot_index": "9", "slots": slots},
            follow_redirects=False,
        )
        bad_index_text = client.post(
            f"/hr/candidates/{CANDIDATE_TWO}/interview",
            data={**base, "selected_slot_index": "many", "slots": slots},
            follow_redirects=False,
        )
        bad_slot_time = client.post(
            f"/hr/candidates/{CANDIDATE_TWO}/interview",
            data={
                **base,
                "slots": json.dumps([{"start_at": "bad", "end_at": "bad"}] * 3),
            },
            follow_redirects=False,
        )
        bad_key = client.post(
            f"/hr/candidates/{CANDIDATE_TWO}/interview",
            data={**base, "_idempotency_key": "short", "slots": slots},
            follow_redirects=False,
        )
        existing = client.post(
            f"/hr/candidates/{CANDIDATE_ONE}/interview",
            data={**base, "slots": slots},
            follow_redirects=False,
        )
    assert bad_json.status_code == 422
    assert "Select one of the proposed slots." in bad_json.text
    assert bad_index.status_code == 422
    assert bad_index_text.status_code == 422
    assert bad_slot_time.status_code == 422
    assert bad_key.status_code == 400
    assert existing.status_code == 409


def test_interview_panel_renders_in_all_locales(seeded: MigratedDb) -> None:
    for lang, expected in (
        ("en", "Scheduled"),
        ("ro", "Programat"),
        ("ru", "Назначено"),
    ):
        with web_client(seeded) as client:
            login(client, DIRECTOR)
            page = client.get(f"/hr/candidates?candidate_id={CANDIDATE_ONE}&lang={lang}")
        assert page.status_code == 200, page.text
        assert page.headers["content-language"] == lang
        assert expected in page.text
        assert "hiring." not in page.text
