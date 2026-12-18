"""Operational endpoint tests."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from staffloop import __version__
from staffloop.bootstrap.app import create_app
from staffloop.bootstrap.settings import Settings
from staffloop.bootstrap.version import API_VERSION, SPEC_VERSION


@pytest.mark.unit
def test_healthz_is_ok(client: TestClient) -> None:
    response = client.get("/healthz")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


@pytest.mark.unit
def test_readyz_checks_sqlite(client: TestClient) -> None:
    response = client.get("/readyz")
    assert response.status_code == 200
    assert response.json() == {"status": "ready", "checks": {"db": "ok"}}


@pytest.mark.unit
def test_readyz_reports_not_configured_without_database() -> None:
    settings = Settings(
        _env_file=None,
        app_env="test",
        secret_key="test-secret-key",
        database_url="",
    )
    with TestClient(create_app(settings)) as client:
        response = client.get("/readyz")
    assert response.status_code == 200
    assert response.json()["checks"]["db"] == "not_configured"


@pytest.mark.unit
def test_version_exposes_the_canonical_contract(client: TestClient) -> None:
    response = client.get("/version")
    assert response.status_code == 200
    body = response.json()
    assert body == {
        "name": "StaffLoop",
        "version": __version__,
        "spec_version": SPEC_VERSION,
        "api_version": API_VERSION,
        "git_sha": "unknown",
        "build_time": "unknown",
        "environment": "demo",
        "schema_version": "unknown",
        "offline": True,
        "ai": "disabled",
    }
    assert "secret" not in str(body).lower()


@pytest.mark.unit
def test_metrics_is_prometheus_text(client: TestClient) -> None:
    response = client.get("/metrics")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/plain")
    assert b"# HELP" in response.content


@pytest.mark.unit
def test_ops_endpoints_allow_the_wait_page_cors(client: TestClient) -> None:
    for path in ("/healthz", "/readyz", "/version"):
        response = client.get(path, headers={"Origin": "https://wait.example"})
        assert response.headers["access-control-allow-origin"] == "*"
        assert response.headers["cache-control"] == "no-store"


@pytest.mark.unit
def test_root_redirects_to_the_product_ui(client: TestClient) -> None:
    response = client.get("/", follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/auth/login?next=/me"
