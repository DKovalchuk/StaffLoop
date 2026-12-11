"""Acceptance smoke contract for the scaffold.

The full AC-01…AC-16 Gherkin suite arrives with T02/T14; this test keeps the acceptance
marker and the operational contract live from T01.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient


@pytest.mark.acceptance
def test_operational_contract(client: TestClient) -> None:
    assert client.get("/healthz").json() == {"status": "ok"}
    version = client.get("/version").json()
    assert version["version"] == "0.1.0"
    assert client.get("/readyz").json()["status"] == "ready"
