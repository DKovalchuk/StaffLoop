"""Natural-language assist endpoint: offline fallback, structured draft and no mutation."""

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
from tests.support.llm import FakeLlm

pytestmark = pytest.mark.integration

DEMO = datetime(2026, 6, 15, 9, 0, tzinfo=ZoneInfo("Europe/Chisinau"))
EMPLOYEE = 7
PAYLOAD = {
    "absence_type": "annual",
    "start_date": "2026-08-10",
    "end_date": "2026-08-12",
    "unit": "calendar_days",
    "reason": "family visit",
    "confidence": 0.9,
}


@pytest.fixture
def seeded(migrated_db: MigratedDb) -> MigratedDb:
    seed_all(migrated_db.engine)
    return migrated_db


def assist_client(seeded: MigratedDb) -> TestClient:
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


def login(client: TestClient, index: int) -> None:
    response = client.post(
        "/api/v1/auth/login", json={"mode": "demo", "user_id": str(user_id(index))}
    )
    assert response.status_code == 200, response.text


def request_count(engine: object) -> int:
    with engine.connect() as connection:  # type: ignore[attr-defined]
        return int(connection.execute(text("SELECT count(*) FROM requests")).scalar_one())


def test_offline_assist_returns_the_form_fallback(seeded: MigratedDb) -> None:
    before = request_count(seeded.engine)
    correlation_id = uuid4()
    with assist_client(seeded) as client:
        login(client, EMPLOYEE)
        response = client.post(
            "/api/v1/me/requests/assist",
            json={"text": "I want annual leave from 10 to 12 August 2026.", "locale": "en"},
            headers={"X-Correlation-ID": str(correlation_id)},
        )
        assert response.status_code == 200, response.text
        assert response.headers["X-Correlation-ID"] == str(correlation_id)
        body = response.json()
        assert body["degraded"] is True
        assert body["form_hint"] == "structured_form"
        assert body["draft"] is None
        assert body["source"] == "offline"
        assert body["warnings"][0]["code"] == "ai_offline"
        version = client.get("/version").json()
        assert version["offline"] is True
        assert version["ai"] == "disabled"
    assert request_count(seeded.engine) == before
    with seeded.engine.connect() as connection:
        audit = (
            connection.execute(
                text(
                    "SELECT action, outcome, after_state, correlation_id FROM audit_logs "
                    "WHERE action = 'ai.nl_intake' ORDER BY chain_seq DESC LIMIT 1"
                )
            )
            .mappings()
            .one()
        )
    assert audit["outcome"] == "success"
    assert audit["correlation_id"] == correlation_id
    assert audit["after_state"]["degraded"] is True


def test_ai_mode_returns_a_draft_without_creating_a_request(seeded: MigratedDb) -> None:
    before = request_count(seeded.engine)
    with assist_client(seeded) as client:
        client.app.state.llm = FakeLlm(payload=PAYLOAD)
        login(client, EMPLOYEE)
        response = client.post(
            "/api/v1/me/requests/assist",
            json={"text": "I want annual leave from 10 to 12 August 2026.", "locale": "en"},
        )
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["degraded"] is False
        assert body["form_hint"] == "edit_draft"
        assert body["source"] == "llm"
        assert body["draft"]["absence_type"] == "annual"
        assert body["draft"]["start_date"] == "2026-08-10"
        assert body["draft"]["end_date"] == "2026-08-12"
    assert request_count(seeded.engine) == before
