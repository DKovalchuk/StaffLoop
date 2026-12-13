"""Request and startup JSON logs at the HTTP/database boundary (T13)."""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient

from staffloop.bootstrap.app import create_app
from staffloop.bootstrap.settings import Settings
from staffloop.core.clock import FixedClock
from tests.integration.support import MigratedDb

pytestmark = pytest.mark.integration

NOW = datetime(2026, 6, 15, 9, 0, tzinfo=ZoneInfo("Europe/Chisinau"))
UTC_TIMESTAMP = "2026-06-15T06:00:00Z"
GIT_SHA = "fedcba9876543210"


def _app(migrated_db: MigratedDb) -> tuple[Any, Settings]:
    settings = Settings(
        _env_file=None,
        app_env="test",
        secret_key="test-secret-key",
        database_url=migrated_db.engine.url.render_as_string(hide_password=False),
        demo_mode=False,
        offline=True,
        git_sha=GIT_SHA,
    )
    app = create_app(settings)
    app.state.clock = FixedClock(NOW)
    return app, settings


def _json_lines(output: str) -> list[dict[str, Any]]:
    return [json.loads(line) for line in output.splitlines() if line.strip()]


def _request_line(output: str) -> dict[str, Any]:
    matches = [item for item in _json_lines(output) if item.get("action") == "http.request"]
    assert len(matches) == 1, matches
    return matches[0]


def test_request_log_is_one_json_line_with_required_fields(
    migrated_db: MigratedDb,
    capsys: pytest.CaptureFixture[str],
) -> None:
    app, settings = _app(migrated_db)
    with TestClient(app) as client:
        response = client.get("/healthz")

    line = _request_line(capsys.readouterr().out)
    assert response.status_code == 200
    assert line["timestamp"] == UTC_TIMESTAMP
    assert line["level"] == "info"
    assert line["version"] == settings.app_version
    assert line["service"] == settings.app_name
    assert line["environment"] == "test"
    assert line["request_id"] == response.headers["X-Request-ID"]
    assert line["correlation_id"] == response.headers["X-Correlation-ID"]
    UUID(line["correlation_id"])
    assert line["trace_id"] == line["request_id"]
    assert line["actor_id"] is None
    assert line["action"] == "http.request"
    assert line["outcome"] == "success"
    assert isinstance(line["duration_ms"], (int, float))
    assert line["error_code"] is None
    assert line["method"] == "GET"
    assert line["route"] == "/healthz"
    assert line["status_code"] == 200


def test_rejected_request_logs_the_typed_error_code(
    migrated_db: MigratedDb,
    capsys: pytest.CaptureFixture[str],
) -> None:
    app, _ = _app(migrated_db)
    with TestClient(app) as client:
        response = client.get("/api/v1/me")

    line = _request_line(capsys.readouterr().out)
    assert response.status_code == 401
    assert line["level"] == "warning"
    assert line["outcome"] == "rejected"
    assert line["status_code"] == 401
    assert line["error_code"] == "authentication_required"


def test_request_log_omits_body_query_headers_and_raw_token(
    migrated_db: MigratedDb,
    capsys: pytest.CaptureFixture[str],
) -> None:
    app, _ = _app(migrated_db)
    marker = "logmarker7f3a"
    raw_token = f"{marker}-offer-token"
    with TestClient(app) as client:
        response = client.post(
            f"/api/v1/offers/{raw_token}/accept?email={marker}%40example.invalid",
            json={"full_name": f"Elena {marker} Rusu", "consent": True, "locale": "ro"},
            headers={
                "Idempotency-Key": "request-log-privacy-0001",
                "Authorization": f"Bearer {marker}",
                "X-CSRF-Token": marker,
                "Cookie": f"sl_session={marker}",
            },
        )

    output = capsys.readouterr().out
    line = _request_line(output)
    assert response.status_code == 401
    assert marker not in output
    assert line["route"] == "/api/v1/offers/{token}/accept"


def test_startup_log_records_build_and_migration_state(
    migrated_db: MigratedDb,
    capsys: pytest.CaptureFixture[str],
) -> None:
    app, settings = _app(migrated_db)
    with TestClient(app):
        pass

    output = capsys.readouterr().out
    matches = [item for item in _json_lines(output) if item.get("action") == "app.startup"]
    assert len(matches) == 1
    line = matches[0]
    with migrated_db.engine.connect() as connection:
        head = connection.execute(sa.text("SELECT version_num FROM alembic_version")).scalar_one()
    assert line["version"] == settings.app_version
    assert line["git_sha"] == GIT_SHA
    assert line["offline"] is True
    assert line["migration_head"] == head
    assert line["scheduler_enabled"] is False
    assert set(line["policy_versions"]) >= {"leave_approval@1", "leave_approval@2"}
    assert "postgresql+psycopg" not in output
    assert "staffloop:staffloop" not in output
