"""Browser smoke test for the compose harness."""

from __future__ import annotations

import os

import pytest
from playwright.sync_api import Page

pytestmark = pytest.mark.e2e

BASE_URL = os.getenv("BASE_URL")


@pytest.mark.skipif(not BASE_URL, reason="BASE_URL is not set; run against compose")
def test_healthz_in_browser(page: Page) -> None:
    assert BASE_URL is not None
    response = page.goto(f"{BASE_URL}/healthz")
    assert response is not None
    assert response.ok
    assert '"status":"ok"' in page.content()
