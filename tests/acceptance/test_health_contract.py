"""Acceptance smoke contract for the scaffold.

The full AC-01…AC-16 Gherkin suite arrives with T02/T14; this test keeps the acceptance
marker and the operational contract live from T01.
"""

from __future__ import annotations

from importlib.metadata import version as distribution_version

import pytest
from fastapi.testclient import TestClient


@pytest.mark.acceptance
def test_operational_contract(client: TestClient) -> None:
    assert client.get("/healthz").json() == {"status": "ok"}
    version = client.get("/version").json()
    assert version["version"] == distribution_version("staffloop")
    assert client.get("/readyz").json()["status"] == "ready"
