"""Hiring offer wizard (T17 slice E1): F-13 two steps, one-time accept link."""

from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from staffloop.bootstrap.app import create_app
from staffloop.bootstrap.documents_registry import ensure_document_templates
from staffloop.bootstrap.seed import seed_all
from staffloop.bootstrap.seed.personas import ORG_ID, user_id
from staffloop.bootstrap.settings import Settings
from staffloop.core.clock import FixedClock
from tests.integration.support import MigratedDb

pytestmark = [pytest.mark.integration, pytest.mark.acceptance]

LOCAL = ZoneInfo("Europe/Chisinau")
DEMO_INSTANT = datetime(2026, 6, 15, 9, 0, tzinfo=LOCAL)
DIRECTOR = 1
MANAGER = 4
CANDIDATE_ONE = "19000000-0000-4000-8000-000000000001"
REQUISITION = "18000000-0000-4000-8000-000000000001"
INTERVIEW = "1a000000-0000-4000-8000-000000000001"
POSITION = "03000000-0000-4000-8000-000000000014"
SCHEDULE_FULL = "08000000-0000-4000-8000-000000000001"
SCHEDULE_PART_TIME = "08000000-0000-4000-8000-000000000003"
CRITERIA = (
    "dossier_accuracy",
    "client_communication",
    "tooling",
    "autonomy",
    "problem_solving",
)
STEP1 = {
    "position_id": POSITION,
    "start_date": "2026-07-06",
    "salary": "15000",
    "probation_months": "3",
}
STEP2 = {
    "work_schedule_id": SCHEDULE_FULL,
    "expires_at": "2026-07-01T17:00",
    "end_date": "2027-01-06",
}


ROOT = Path(__file__).resolve().parents[2]
MANIFEST = ROOT / "templates" / "documents" / "manifest.json"


@pytest.fixture
def seeded(migrated_db: MigratedDb) -> MigratedDb:
    seed_all(migrated_db.engine)
    ensure_document_templates(
        migrated_db.engine, organization_id=ORG_ID, manifest=MANIFEST, now=DEMO_INSTANT
    )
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


def _complete_scorecards(client: TestClient) -> str:
    """Submit the pending second scorecard so the candidate reaches `decision`."""
    login(client, MANAGER)
    manager_csrf = csrf_token(client)
    data: dict[str, str] = {
        "_csrf": manager_csrf,
        "_idempotency_key": "t17e-scorecard-000001",
        "interview_id": INTERVIEW,
        "recommendation": "hire",
        "summary": "Complete assessment for the offer stage",
    }
    for criterion in CRITERIA:
        data[f"rating_{criterion}"] = "4"
    response = client.post(
        f"/hr/candidates/{CANDIDATE_ONE}/scorecard",
        data=data,
        follow_redirects=False,
    )
    assert response.status_code == 303, response.text
    login(client, DIRECTOR)
    return csrf_token(client)


def _post(
    client: TestClient,
    csrf: str,
    *,
    step: str,
    key: str,
    **fields: str,
) -> object:
    data: dict[str, str] = {
        "_csrf": csrf,
        "_step": step,
        "_idempotency_key": key,
        **STEP1,
        **fields,
    }
    return client.post(
        f"/hr/candidates/{CANDIDATE_ONE}/offer",
        data=data,
        follow_redirects=False,
    )


def test_offer_wizard_renders_both_steps(seeded: MigratedDb) -> None:
    with web_client(seeded) as client:
        login(client, DIRECTOR)
        csrf = csrf_token(client)
        page = client.get(f"/hr/candidates/{CANDIDATE_ONE}/offer?lang=en")
        step2 = _post(client, csrf, step="1", key="t17e-wizard-000001", **STEP1)
    assert page.status_code == 200, page.text
    assert 'data-testid="page-offer"' in page.text
    assert 'data-testid="form-offer-step1"' in page.text
    assert 'name="position_id"' in page.text
    assert 'name="start_date"' in page.text
    assert 'name="salary"' in page.text
    assert 'name="probation_months"' in page.text
    assert step2.status_code == 200, step2.text
    assert 'data-testid="form-offer-step2"' in step2.text
    # The schedule select only offers the requisition FTE (1.0), not the 0.5 FTE row.
    assert SCHEDULE_FULL in step2.text
    assert SCHEDULE_PART_TIME not in step2.text
    assert 'name="work_schedule_id"' in step2.text
    assert 'name="expires_at"' in step2.text
    assert 'name="send"' in step2.text
    # The seeded requisition is fixed-term, so step 2 asks for the contract end date.
    assert 'name="end_date"' in step2.text


def test_offer_happy_path_shows_the_link_once(seeded: MigratedDb) -> None:
    with web_client(seeded) as client:
        csrf = _complete_scorecards(client)
        # A decision-stage candidate card offers the wizard entry.
        board = client.get(f"/hr/candidates?candidate_id={CANDIDATE_ONE}&lang=en")
        assert f'href="/hr/candidates/{CANDIDATE_ONE}/offer"' in board.text
        first = _post(client, csrf, step="1", key="t17e-happy-0000001", **STEP1)
        assert first.status_code == 200, first.text
        result = _post(
            client,
            csrf,
            step="2",
            key="t17e-happy-0000001",
            **STEP2,
            send="on",
        )
        assert result.status_code == 200, result.text
        match = re.search(r'id="offer-accept-link"[^>]*value="([^"]+)"', result.text)
        assert match is not None and match.group(1), result.text
        accept_link = match.group(1)
        raw_token = accept_link.split("offer_token=")[1]

        assert (
            count(
                seeded.engine,
                "SELECT count(*) FROM offers WHERE candidate_id = :id",
                id=CANDIDATE_ONE,
            )
            == 1
        )
        assert (
            count(
                seeded.engine,
                "SELECT count(*) FROM offers WHERE candidate_id = :id AND status = 'sent'",
                id=CANDIDATE_ONE,
            )
            == 1
        )
        assert (
            count(
                seeded.engine,
                "SELECT count(*) FROM candidates WHERE id = :id AND status = 'offer_sent'",
                id=CANDIDATE_ONE,
            )
            == 1
        )

        # The raw token never appears again: a fresh GET of the wizard has no link.
        fresh = client.get(f"/hr/candidates/{CANDIDATE_ONE}/offer?lang=en")
        assert fresh.status_code == 200
        assert raw_token not in fresh.text
        assert "offer_token" not in fresh.text

        # Replaying the same step-2 request creates no second offer.
        replay = _post(
            client,
            csrf,
            step="2",
            key="t17e-happy-0000001",
            **STEP2,
            send="on",
        )
        assert replay.status_code == 200, replay.text
        assert (
            count(
                seeded.engine,
                "SELECT count(*) FROM offers WHERE candidate_id = :id",
                id=CANDIDATE_ONE,
            )
            == 1
        )


def test_fixed_term_requires_end_date(seeded: MigratedDb) -> None:
    with web_client(seeded) as client:
        login(client, DIRECTOR)
        csrf = csrf_token(client)
        _post(client, csrf, step="1", key="t17e-term-00000001", **STEP1)
        response = _post(
            client,
            csrf,
            step="2",
            key="t17e-term-00000001",
            work_schedule_id=SCHEDULE_FULL,
            expires_at=STEP2["expires_at"],
            send="on",
        )
    assert response.status_code == 422, response.text
    assert "This requisition requires an end date." in response.text


def test_indefinite_requisition_rejects_end_date(seeded: MigratedDb) -> None:
    with seeded.engine.begin() as connection:
        connection.execute(
            text("UPDATE requisitions SET term_type = 'indefinite' WHERE id = :id"),
            {"id": REQUISITION},
        )
    with web_client(seeded) as client:
        login(client, DIRECTOR)
        csrf = csrf_token(client)
        _post(client, csrf, step="1", key="t17e-indef-0000001", **STEP1)
        response = _post(
            client,
            csrf,
            step="2",
            key="t17e-indef-0000001",
            **STEP2,
            send="on",
        )
    assert response.status_code == 422, response.text
    assert "must not have an end date" in response.text


def test_salary_outside_the_requisition_range_is_422(seeded: MigratedDb) -> None:
    with web_client(seeded) as client:
        login(client, DIRECTOR)
        csrf = csrf_token(client)
        response = _post(
            client,
            csrf,
            step="1",
            key="t17e-salary-000001",
            **{**STEP1, "salary": "999999"},
        )
    assert response.status_code == 422, response.text
    assert "within the requisition range" in response.text


def test_offer_wizard_rejects_malformed_dates_and_probation(seeded: MigratedDb) -> None:
    with web_client(seeded) as client:
        login(client, DIRECTOR)
        csrf = csrf_token(client)
        bad_start = _post(
            client,
            csrf,
            step="1",
            key="t17e-baddate-000001",
            **{**STEP1, "start_date": "not-a-date"},
        )
        bad_probation = _post(
            client,
            csrf,
            step="1",
            key="t17e-badprob-000001",
            **{**STEP1, "probation_months": "many"},
        )
        _post(client, csrf, step="1", key="t17e-badexp-0000001", **STEP1)
        bad_expires = _post(
            client,
            csrf,
            step="2",
            key="t17e-badexp-0000001",
            **{**STEP2, "expires_at": "not-a-datetime"},
            send="on",
        )
    assert bad_start.status_code == 422, bad_start.text
    assert bad_probation.status_code == 422, bad_probation.text
    assert bad_expires.status_code == 422, bad_expires.text


def test_schedule_outside_the_requisition_fte_is_422(seeded: MigratedDb) -> None:
    with web_client(seeded) as client:
        login(client, DIRECTOR)
        csrf = csrf_token(client)
        _post(client, csrf, step="1", key="t17e-sched-0000001", **STEP1)
        response = _post(
            client,
            csrf,
            step="2",
            key="t17e-sched-0000001",
            **{**STEP2, "work_schedule_id": SCHEDULE_PART_TIME},
            send="on",
        )
    assert response.status_code == 422, response.text
    assert "Select a work schedule" in response.text


def test_incomplete_scorecards_block_a_sent_offer(seeded: MigratedDb) -> None:
    with web_client(seeded) as client:
        login(client, DIRECTOR)
        csrf = csrf_token(client)
        _post(client, csrf, step="1", key="t17e-blind-0000001", **STEP1)
        response = _post(
            client,
            csrf,
            step="2",
            key="t17e-blind-0000001",
            **STEP2,
            send="on",
        )
    assert response.status_code == 409, response.text
    assert "scorecards are not complete" in response.text
    assert (
        count(
            seeded.engine, "SELECT count(*) FROM offers WHERE candidate_id = :id", id=CANDIDATE_ONE
        )
        == 0
    )


def test_offer_wizard_requires_csrf(seeded: MigratedDb) -> None:
    with web_client(seeded) as client:
        login(client, DIRECTOR)
        response = client.post(
            f"/hr/candidates/{CANDIDATE_ONE}/offer",
            data={"_step": "1", **STEP1},
            follow_redirects=False,
        )
    assert response.status_code == 403
    assert "csrf" in response.text.lower()


def test_offer_api_returns_the_accept_token_exactly_once(seeded: MigratedDb) -> None:
    with web_client(seeded) as client:
        csrf = _complete_scorecards(client)
        payload = {
            "candidate_id": CANDIDATE_ONE,
            "requisition_id": REQUISITION,
            "position_id": POSITION,
            "start_date": "2026-07-06",
            "salary": {"amount": "15000.00", "currency": "MDL"},
            "probation_months": 3,
            "work_schedule_id": SCHEDULE_FULL,
            "end_date": "2027-01-06",
            "expires_at": "2026-07-01T17:00:00+03:00",
            "locale": "ro",
            "send": True,
        }
        headers = {
            "X-CSRF-Token": csrf,
            "Idempotency-Key": "t17e-api-offer-0001",
        }
        created = client.post("/api/v1/hr/offers", json=payload, headers=headers)
        assert created.status_code == 201, created.text
        body = created.json()
        raw_token = body.get("accept_token")
        assert raw_token, body
        assert body["accept_link"].startswith("/documents/")
        assert f"offer_token={raw_token}" in body["accept_link"]

        # No GET re-exposes the raw token.
        listing = client.get("/api/v1/hr/candidates?page=1&page_size=100")
        assert listing.status_code == 200, listing.text
        assert raw_token not in listing.text
        page = client.get(f"/hr/candidates?candidate_id={CANDIDATE_ONE}&lang=en")
        assert raw_token not in page.text

        # A replayed create returns the stored body without a second token or offer.
        replay = client.post("/api/v1/hr/offers", json=payload, headers=headers)
        assert replay.status_code == 201, replay.text
        assert replay.headers.get("Idempotency-Replayed") == "true"
        assert replay.json().get("accept_token") is None
        assert (
            count(
                seeded.engine,
                "SELECT count(*) FROM offers WHERE candidate_id = :id",
                id=CANDIDATE_ONE,
            )
            == 1
        )


def test_offer_wizard_renders_in_all_locales(seeded: MigratedDb) -> None:
    for lang, expected in (
        ("en", "Create a job offer"),
        ("ro", "Creează o ofertă de angajare"),
        ("ru", "Создать предложение о работе"),
    ):
        with web_client(seeded) as client:
            login(client, DIRECTOR)
            page = client.get(f"/hr/candidates/{CANDIDATE_ONE}/offer?lang={lang}")
        assert page.status_code == 200, page.text
        assert page.headers["content-language"] == lang
        assert expected in page.text
        assert "hiring." not in page.text
