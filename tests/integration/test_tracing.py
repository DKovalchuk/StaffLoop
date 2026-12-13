"""Correlation ids at the API boundary over a migrated schema (SPEC/20, T23)."""

from __future__ import annotations

from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from staffloop.bootstrap.app import create_app
from staffloop.bootstrap.settings import Settings
from tests.integration.support import MigratedDb

pytestmark = pytest.mark.integration


def api_client(migrated_db: MigratedDb) -> TestClient:
    settings = Settings(
        _env_file=None,
        app_env="test",
        secret_key="test-secret-key",
        database_url=migrated_db.engine.url.render_as_string(hide_password=False),
        demo_mode=True,
        offline=True,
    )
    return TestClient(create_app(settings))


def test_tracing_headers_and_problem_details(migrated_db: MigratedDb) -> None:
    request_id = "trace-request-1001"
    with api_client(migrated_db) as client:
        response = client.get("/api/v1/admin/roles", headers={"X-Request-ID": request_id})
        invalid = client.get(
            "/api/v1/admin/roles",
            headers={"X-Request-ID": request_id, "X-Correlation-ID": "invalid-correlation"},
        )

    assert response.status_code == 401
    body = response.json()
    assert response.headers["X-Request-ID"] == request_id
    assert body["request_id"] == request_id
    assert body["correlation_id"] == response.headers["X-Correlation-ID"]
    assert UUID(body["correlation_id"])

    assert invalid.status_code == 400
    assert invalid.json()["code"] == "validation_failed"
    assert invalid.json()["errors"][0]["pointer"] == "X-Correlation-ID"
    assert UUID(invalid.headers["X-Correlation-ID"])
