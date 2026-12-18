"""P13 tokenized offer document page (T17 slice E2): metadata, field map, F-19 accept."""

from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path
from uuid import uuid4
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
EMPLOYEE = 3
CANDIDATE_ONE = "19000000-0000-4000-8000-000000000001"
REQUISITION = "18000000-0000-4000-8000-000000000001"
INTERVIEW = "1a000000-0000-4000-8000-000000000001"
POSITION = "03000000-0000-4000-8000-000000000014"
SCHEDULE = "08000000-0000-4000-8000-000000000001"
CRITERIA = (
    "dossier_accuracy",
    "client_communication",
    "tooling",
    "autonomy",
    "problem_solving",
)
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


def scalar(engine: object, sql: str, **params: object) -> object:
    with engine.connect() as connection:  # type: ignore[attr-defined]
        return connection.execute(text(sql), params).scalar_one()


def _create_sent_offer(client: TestClient) -> tuple[str, str]:
    """Complete the scorecards, then send an offer through the public API."""
    login(client, MANAGER)
    manager_csrf = csrf_token(client)
    scorecard: dict[str, str] = {
        "_csrf": manager_csrf,
        "_idempotency_key": "t17e2-scorecard-00001",
        "interview_id": INTERVIEW,
        "recommendation": "hire",
        "summary": "Complete assessment for the offer stage",
    }
    for criterion in CRITERIA:
        scorecard[f"rating_{criterion}"] = "4"
    submitted = client.post(
        f"/hr/candidates/{CANDIDATE_ONE}/scorecard",
        data=scorecard,
        follow_redirects=False,
    )
    assert submitted.status_code == 303, submitted.text

    login(client, DIRECTOR)
    csrf = csrf_token(client)
    payload = {
        "candidate_id": CANDIDATE_ONE,
        "requisition_id": REQUISITION,
        "position_id": POSITION,
        "start_date": "2026-07-06",
        "salary": {"amount": "15000.00", "currency": "MDL"},
        "probation_months": 3,
        "work_schedule_id": SCHEDULE,
        "end_date": "2027-01-06",
        "expires_at": "2026-07-01T17:00:00+03:00",
        "locale": "en",
        "send": True,
    }
    created = client.post(
        "/api/v1/hr/offers",
        json=payload,
        headers={"X-CSRF-Token": csrf, "Idempotency-Key": "t17e2-offer-000001"},
    )
    assert created.status_code == 201, created.text
    body = created.json()
    token = body.get("accept_token")
    link = body.get("accept_link")
    assert token and link, body
    return str(token), str(link)


def test_p13_renders_metadata_and_the_field_map_body(seeded: MigratedDb) -> None:
    with web_client(seeded) as client:
        _token, link = _create_sent_offer(client)
        page = client.get(link + "&lang=en")
    assert page.status_code == 200, page.text
    assert 'data-testid="page-document"' in page.text
    assert 'data-testid="region-document-meta"' in page.text
    document_sha = str(
        scalar(
            seeded.engine,
            "SELECT sha256 FROM documents WHERE offer_id IS NOT NULL AND family = 'offer'",
        )
    )
    doc_number = str(
        scalar(
            seeded.engine,
            "SELECT doc_number FROM documents WHERE offer_id IS NOT NULL AND family = 'offer'",
        )
    )
    # Metadata block: family, locale, template version, truncated hash, number, status.
    assert document_sha[:12] in page.text
    assert doc_number in page.text
    assert 'data-testid="status-generated"' in page.text
    # The body mirrors the DOCX field map: signer, salary and offer number values.
    assert "Ursu Alexandru" in page.text
    assert "15 000,00 MDL" in page.text
    assert "OF-2026-0001" in page.text
    # F-19 accept form and the download action.
    assert 'data-testid="form-accept-offer"' in page.text
    accept_form = re.search(
        r'<form[^>]*data-testid="form-accept-offer"[^>]*>', page.text, re.DOTALL
    )
    assert accept_form is not None
    assert 'data-msg-accepted="' in accept_form.group(0)
    assert 'name="full_name"' in page.text
    assert 'name="consent"' in page.text
    assert 'data-testid="btn-download-docx"' in page.text
    assert "format=docx" in page.text


def test_p13_requires_a_valid_token_and_keeps_session_rules(seeded: MigratedDb) -> None:
    with web_client(seeded) as client:
        token, link = _create_sent_offer(client)
        document_path = link.split("?")[0]

        client.cookies.clear()
        anonymous = client.get(document_path + "?lang=en")
        foreign = client.get(
            document_path + "?offer_token=deadbeefdeadbeefdeadbeefdeadbeef&lang=en"
        )

        with seeded.engine.begin() as connection:
            # ck_offers_expiry requires expires_at > created_at, so shift both into the past.
            connection.execute(
                text(
                    "UPDATE offers SET created_at = '2026-06-01T00:00:00+00', "
                    "expires_at = '2026-06-05T00:00:00+00', "
                    "token_expires_at = '2026-06-05T00:00:00+00' WHERE candidate_id = :id"
                ),
                {"id": CANDIDATE_ONE},
            )
        expired = client.get(link + "&lang=en")

        login(client, DIRECTOR)
        staff = client.get(document_path + "?lang=en")
        client.cookies.clear()
        login(client, EMPLOYEE)
        stranger = client.get(document_path + "?lang=en")

    assert anonymous.status_code == 404
    assert foreign.status_code == 404
    assert expired.status_code == 404
    # The staff session view keeps the existing rules and never carries a raw token.
    assert staff.status_code == 200, staff.text
    assert 'data-testid="form-accept-offer"' not in staff.text
    assert "offer_token" not in staff.text
    assert token not in staff.text
    assert stranger.status_code == 404


def test_p13_non_offer_documents_follow_session_rules(seeded: MigratedDb) -> None:
    with web_client(seeded) as client:
        _create_sent_offer(client)
        ordin_id = str(
            scalar(seeded.engine, "SELECT id FROM documents WHERE family = 'ordin' LIMIT 1")
        )
        client.cookies.clear()
        anonymous = client.get(f"/documents/{ordin_id}?lang=en")
        bogus_token = client.get(
            f"/documents/{ordin_id}?offer_token=deadbeefdeadbeefdeadbeefdeadbeef&lang=en"
        )
        login(client, DIRECTOR)
        staff = client.get(f"/documents/{ordin_id}?lang=en")

    assert anonymous.status_code == 404
    assert bogus_token.status_code == 404
    assert staff.status_code == 200, staff.text
    assert 'data-testid="form-accept-offer"' not in staff.text


def test_p13_docx_download_honours_the_token(seeded: MigratedDb) -> None:
    with web_client(seeded) as client:
        _token, link = _create_sent_offer(client)
        download = client.get(link + "&format=docx")
        api_download = client.get(
            f"/api/v1/documents/{link.split('/')[-1].split('?')[0]}?offer_token={_token}"
        )
    assert download.status_code == 200, download.text
    assert download.content.startswith(b"PK")
    assert ".docx" in download.headers["content-disposition"]
    assert download.headers["x-content-type-options"] == "nosniff"
    document_sha = str(
        scalar(
            seeded.engine,
            "SELECT sha256 FROM documents WHERE offer_id IS NOT NULL AND family = 'offer'",
        )
    )
    assert download.headers["etag"] == f'"{document_sha}"'
    assert download.headers["x-template-version"]
    # The API documents read accepts the candidate token as well (SPEC/04 documents_read).
    assert api_download.status_code == 200, api_download.text
    assert api_download.content.startswith(b"PK")
    assert api_download.headers["etag"] == f'"{document_sha}"'


def test_p13_accept_flow_is_single_use(seeded: MigratedDb) -> None:
    with web_client(seeded) as client:
        token, link = _create_sent_offer(client)
        accept_path = f"/api/v1/offers/{token}/accept"

        no_consent = client.post(
            accept_path,
            json={"full_name": "Alexandru Ursu", "consent": False, "locale": "en"},
            headers={"Idempotency-Key": "t17e2-accept-00001"},
        )
        accepted = client.post(
            accept_path,
            json={"full_name": "Alexandru Ursu", "consent": True, "locale": "en"},
            headers={"Idempotency-Key": "t17e2-accept-00002"},
        )
        page_after = client.get(link + "&lang=en")
        repeat = client.post(
            accept_path,
            json={"full_name": "Alexandru Ursu", "consent": True, "locale": "en"},
            headers={"Idempotency-Key": "t17e2-accept-00003"},
        )

    assert no_consent.status_code == 422, no_consent.text
    assert accepted.status_code == 201, accepted.text
    assert accepted.json()["offer_status"] == "accepted"
    assert accepted.json()["employee"]["status"] == "active"
    assert repeat.status_code == 409, repeat.text
    assert repeat.json()["code"] == "offer_already_accepted"
    # The page renders the accepted state instead of an enabled form.
    assert page_after.status_code == 200, page_after.text
    assert 'data-testid="status-accepted"' in page_after.text
    assert 'data-testid="form-accept-offer"' not in page_after.text
    assert (
        scalar(
            seeded.engine,
            "SELECT count(*) FROM employees WHERE person_id = (SELECT person_id FROM candidates WHERE id = :id)",
            id=CANDIDATE_ONE,
        )
        == 1
    )


def test_tokenized_read_is_audited_with_public_token(seeded: MigratedDb) -> None:
    with web_client(seeded) as client:
        _token, link = _create_sent_offer(client)
        page = client.get(link + "&lang=en")
        assert page.status_code == 200
        with seeded.engine.connect() as connection:
            rows = connection.execute(
                text(
                    "SELECT after_state FROM audit_logs "
                    "WHERE action = 'read_access_sensitive' ORDER BY occurred_at DESC"
                )
            ).all()
    assert rows, "tokenized read must be audited"
    assert any(
        row.after_state is not None and row.after_state.get("public_token") is True for row in rows
    )


def test_p13_renders_in_all_locales(seeded: MigratedDb) -> None:
    with web_client(seeded) as client:
        _token, link = _create_sent_offer(client)
    for lang, expected in (
        ("en", "Job offer"),
        ("ro", "Ofertă de angajare"),
        ("ru", "Предложение о работе"),
    ):
        with web_client(seeded) as client:
            page = client.get(f"{link}&lang={lang}")
        assert page.status_code == 200, page.text
        assert page.headers["content-language"] == lang
        assert expected in page.text
        assert "hiring." not in page.text
        assert "document." not in page.text


def test_api_document_read_without_a_token_keeps_session_rules(seeded: MigratedDb) -> None:
    with web_client(seeded) as client:
        _token, link = _create_sent_offer(client)
        document_id = link.split("/")[-1].split("?")[0]

        client.cookies.clear()
        anonymous = client.get(f"/api/v1/documents/{document_id}")

        login(client, DIRECTOR)
        # A fresh UUID cannot collide with the generated document id.
        unknown = client.get(f"/api/v1/documents/{uuid4()}")

    # No session and no token: 401, never a document oracle.
    assert anonymous.status_code == 401, anonymous.text
    assert unknown.status_code == 404, unknown.text
