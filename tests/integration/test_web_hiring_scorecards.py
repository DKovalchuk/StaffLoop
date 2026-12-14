"""Hiring blind scorecards UI (T17 slice D2): scoped page, F-12, sealed and dissent."""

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
DEMO_INSTANT = datetime(2026, 6, 15, 9, 0, tzinfo=LOCAL)
DIRECTOR = 1
MANAGER = 4
SUBMITTED_INTERVIEWER = 5
UNASSIGNED_EMPLOYEE = 6
CANDIDATE_ONE = "19000000-0000-4000-8000-000000000001"
INTERVIEW = "1a000000-0000-4000-8000-000000000001"
CRITERIA = (
    "dossier_accuracy",
    "client_communication",
    "tooling",
    "autonomy",
    "problem_solving",
)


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


def _submit(
    client: TestClient,
    csrf: str,
    *,
    recommendation: str = "no_hire",
    summary: str = "Confidential manager assessment",
    key: str = "hiring-ui-scorecard-0001",
) -> object:
    data: dict[str, str] = {
        "_csrf": csrf,
        "_idempotency_key": key,
        "interview_id": INTERVIEW,
        "recommendation": recommendation,
        "summary": summary,
    }
    for criterion in CRITERIA:
        data[f"rating_{criterion}"] = "4"
    return client.post(
        f"/hr/candidates/{CANDIDATE_ONE}/scorecard",
        data=data,
        follow_redirects=False,
    )


def test_assigned_manager_opens_the_scoped_page(seeded: MigratedDb) -> None:
    with web_client(seeded) as client:
        login(client, MANAGER)
        page = client.get(f"/hr/candidates?candidate_id={CANDIDATE_ONE}&lang=en")
    assert page.status_code == 200, page.text
    assert 'data-testid="candidate-scoped"' in page.text
    assert "Alexandru Ursu" in page.text
    assert 'data-testid="scorecard-form"' in page.text
    assert page.text.count('name="rating_') == 5
    assert 'name="recommendation"' in page.text
    assert 'name="summary"' in page.text
    assert "Diana Popa" not in page.text
    assert 'id="candidates-board"' not in page.text


def test_unassigned_and_unknown_candidates_are_not_visible(seeded: MigratedDb) -> None:
    with web_client(seeded) as client:
        login(client, UNASSIGNED_EMPLOYEE)
        unassigned = client.get(f"/hr/candidates?candidate_id={CANDIDATE_ONE}&lang=en")
        unknown = client.get(f"/hr/candidates?candidate_id={uuid4()}&lang=en")
        invalid = client.get("/hr/candidates?candidate_id=not-a-uuid&lang=en")
        login(client, DIRECTOR)
        board = client.get(f"/hr/candidates?candidate_id={CANDIDATE_ONE}&lang=en")
    assert unassigned.status_code == 404
    assert unknown.status_code == 404
    assert invalid.status_code == 404
    assert board.status_code == 200
    assert 'id="candidates-board"' in board.text


def test_submit_seals_the_card_and_hr_sees_only_the_state(seeded: MigratedDb) -> None:
    with web_client(seeded) as client:
        login(client, MANAGER)
        csrf = csrf_token(client)
        submitted = _submit(client, csrf)
        assert submitted.status_code == 303, submitted.text
        assert "flash=scorecard_submitted" in submitted.headers["location"]
        sealed = client.get(submitted.headers["location"] + "&lang=en")
        login(client, DIRECTOR)
        hr_page = client.get(f"/hr/candidates?candidate_id={CANDIDATE_ONE}&lang=en")
    assert sealed.status_code == 200
    assert "Your scorecard is sealed." in sealed.text
    assert 'data-testid="scorecard-form"' not in sealed.text
    assert hr_page.status_code == 200
    assert "2/2" in hr_page.text
    assert "Confidential manager assessment" not in hr_page.text
    assert "Strong dossier accuracy" not in hr_page.text
    assert (
        count(
            seeded.engine,
            "SELECT count(*) FROM scorecards WHERE interview_id = :id AND submitted_at IS NOT NULL",
            id=INTERVIEW,
        )
        == 2
    )
    assert (
        count(
            seeded.engine,
            "SELECT count(*) FROM scorecards WHERE interviewer_user_id = :user",
            user=user_id(MANAGER),
        )
        == 1
    )


def test_dissent_flagged_when_recommendations_differ(seeded: MigratedDb) -> None:
    with web_client(seeded) as client:
        login(client, MANAGER)
        csrf = csrf_token(client)
        submitted = _submit(client, csrf, recommendation="no_hire")
        assert submitted.status_code == 303, submitted.text
        login(client, DIRECTOR)
        hr_page = client.get(f"/hr/candidates?candidate_id={CANDIDATE_ONE}&lang=en")
    assert hr_page.status_code == 200
    assert 'data-testid="scorecard-dissent"' in hr_page.text
    assert "Recommendations differ" in hr_page.text


def test_no_dissent_when_recommendations_agree(seeded: MigratedDb) -> None:
    with web_client(seeded) as client:
        login(client, MANAGER)
        csrf = csrf_token(client)
        submitted = _submit(client, csrf, recommendation="hire")
        assert submitted.status_code == 303, submitted.text
        login(client, DIRECTOR)
        hr_page = client.get(f"/hr/candidates?candidate_id={CANDIDATE_ONE}&lang=en")
    assert hr_page.status_code == 200
    assert "2/2" in hr_page.text
    assert 'data-testid="scorecard-dissent"' not in hr_page.text


def test_repeat_submission_is_a_conflict(seeded: MigratedDb) -> None:
    with web_client(seeded) as client:
        login(client, MANAGER)
        csrf = csrf_token(client)
        first = _submit(client, csrf, key="hiring-ui-scorecard-repeat-0001")
        assert first.status_code == 303, first.text
        second = _submit(client, csrf, key="hiring-ui-scorecard-repeat-0002")
    assert second.status_code == 409
    assert 'data-testid="scorecard-form-errors"' in second.text
    assert (
        count(
            seeded.engine,
            "SELECT count(*) FROM scorecards WHERE interviewer_user_id = :user",
            user=user_id(MANAGER),
        )
        == 1
    )


def test_scorecard_validation_and_csrf(seeded: MigratedDb) -> None:
    with web_client(seeded) as client:
        login(client, MANAGER)
        csrf = csrf_token(client)
        data = {
            "_csrf": csrf,
            "_idempotency_key": "hiring-ui-scorecard-invalid-0001",
            "interview_id": INTERVIEW,
            "recommendation": "bogus",
            "summary": "",
        }
        for criterion in CRITERIA:
            data[f"rating_{criterion}"] = "0" if criterion == "tooling" else "4"
        invalid = client.post(
            f"/hr/candidates/{CANDIDATE_ONE}/scorecard",
            data=data,
            follow_redirects=False,
        )
        assert invalid.status_code == 422, invalid.text
        assert "Rate all five competencies from 1 to 5." in invalid.text
        assert "Select a recommendation." in invalid.text
        assert "Enter a summary up to 4000 characters." in invalid.text

        no_csrf_data = {key: value for key, value in data.items() if key != "_csrf"}
        no_csrf = client.post(
            f"/hr/candidates/{CANDIDATE_ONE}/scorecard",
            data=no_csrf_data,
            follow_redirects=False,
        )
        assert no_csrf.status_code == 403
        assert "csrf" in no_csrf.text.lower()

        valid = {key: value for key, value in data.items()}
        valid["recommendation"] = "hire"
        valid["summary"] = "Valid summary"
        for criterion in CRITERIA:
            valid[f"rating_{criterion}"] = "4"
        valid["_idempotency_key"] = "short"
        bad_key = client.post(
            f"/hr/candidates/{CANDIDATE_ONE}/scorecard",
            data=valid,
            follow_redirects=False,
        )
    assert bad_key.status_code == 400
    assert (
        count(
            seeded.engine,
            "SELECT count(*) FROM scorecards WHERE submitted_at IS NOT NULL AND interview_id = :id",
            id=INTERVIEW,
        )
        == 1
    )


def test_hr_submit_error_renders_the_board_inline(seeded: MigratedDb) -> None:
    with web_client(seeded) as client:
        login(client, DIRECTOR)
        csrf = csrf_token(client)
        response = client.post(
            f"/hr/candidates/{CANDIDATE_ONE}/scorecard",
            data={
                "_csrf": csrf,
                "_idempotency_key": "hiring-ui-scorecard-hr-0001",
                "interview_id": INTERVIEW,
                "recommendation": "hire",
                "summary": "Director is not on the panel",
                "rating_dossier_accuracy": "4",
                "rating_client_communication": "4",
                "rating_tooling": "4",
                "rating_autonomy": "4",
                "rating_problem_solving": "4",
            },
            follow_redirects=False,
        )
    assert response.status_code == 403
    assert 'data-testid="scorecard-form-errors"' in response.text
    assert 'id="candidates-board"' in response.text


def test_scorecard_validation_edge_branches(seeded: MigratedDb) -> None:
    with web_client(seeded) as client:
        login(client, MANAGER)
        csrf = csrf_token(client)
        base = {
            "_csrf": csrf,
            "recommendation": "hire",
            "summary": "Valid summary",
            "rating_dossier_accuracy": "4",
            "rating_client_communication": "4",
            "rating_tooling": "4",
            "rating_autonomy": "4",
            "rating_problem_solving": "4",
        }
        non_numeric = client.post(
            f"/hr/candidates/{CANDIDATE_ONE}/scorecard",
            data={
                **base,
                "_idempotency_key": "hiring-ui-scorecard-edge-0001",
                "interview_id": INTERVIEW,
                "rating_tooling": "not-a-number",
            },
            follow_redirects=False,
        )
        bad_interview = client.post(
            f"/hr/candidates/{CANDIDATE_ONE}/scorecard",
            data={
                **base,
                "_idempotency_key": "hiring-ui-scorecard-edge-0002",
                "interview_id": "not-a-uuid",
            },
            follow_redirects=False,
        )
    assert non_numeric.status_code == 422
    assert "Rate all five competencies from 1 to 5." in non_numeric.text
    assert bad_interview.status_code == 422
    assert "The interview is missing." in bad_interview.text


def test_scoped_page_renders_in_all_locales(seeded: MigratedDb) -> None:
    for lang, expected in (
        ("en", "Interview scorecard"),
        ("ro", "Fișă de evaluare a interviului"),
        ("ru", "Оценочный лист собеседования"),
    ):
        with web_client(seeded) as client:
            login(client, MANAGER)
            page = client.get(f"/hr/candidates?candidate_id={CANDIDATE_ONE}&lang={lang}")
        assert page.status_code == 200, page.text
        assert page.headers["content-language"] == lang
        assert expected in page.text
        assert "hiring." not in page.text
