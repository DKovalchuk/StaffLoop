"""Production-harness smoke tests (T13).

Run against the compose stack with ``BASE_URL=http://127.0.0.1:8000 make prod-smoke``.
The checks are read-only and do not need the demo seed or an LLM key.
"""

from __future__ import annotations

import os
from collections.abc import Iterator

import httpx
import pytest

pytestmark = pytest.mark.prod_smoke

BASE_URL = os.getenv("BASE_URL", "http://127.0.0.1:8000")


@pytest.fixture(scope="module")
def client() -> Iterator[httpx.Client]:
    with httpx.Client(base_url=BASE_URL, timeout=10.0) as http:
        yield http


def test_healthz_is_ok(client: httpx.Client) -> None:
    response = client.get("/healthz")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_readyz_reports_the_database(client: httpx.Client) -> None:
    response = client.get("/readyz")

    assert response.status_code == 200
    assert response.json()["status"] == "ready"
    assert response.json()["checks"]["db"] == "ok"


def test_version_exposes_build_identity_without_secrets(client: httpx.Client) -> None:
    response = client.get("/version")

    body = response.json()
    assert response.status_code == 200
    assert body["version"]
    assert body["spec_version"]
    assert body["api_version"] == "v1"
    assert body["environment"] in {"demo", "ai", "prod_harness"}
    assert body["environment"] == "prod_harness"
    assert body["schema_version"]
    assert isinstance(body["offline"], bool)
    assert "secret" not in response.text.lower()
    assert "password" not in response.text.lower()


def test_metrics_is_prometheus_text(client: httpx.Client) -> None:
    response = client.get("/metrics")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/plain")
    assert "# HELP" in response.text


def test_login_page_renders(client: httpx.Client) -> None:
    response = client.get("/auth/login")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    assert "StaffLoop" in response.text
