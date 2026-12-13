"""Destructive demo reset (P16); kept last because it truncates and reseeds the demo DB."""

from __future__ import annotations

import re

import pytest
from playwright.sync_api import Page, expect

from tests.e2e.conftest import login_as, open_ledger

pytestmark = pytest.mark.e2e


def test_demo_reset_restores_seed_session_and_clock(page: Page) -> None:
    login_as(page, "Andrei Rusu")
    open_ledger(page)
    page.locator("#reset-reason").fill("e2e destructive reset")
    page.get_by_role("button", name="Сбросить и пересоздать").click()
    expect(page).to_have_url(re.compile(r"/auth/login\?flash=demo_reset"))
    expect(page.get_by_role("button", name=re.compile("^Cristina Borta"))).to_be_visible()
    login_as(page, "Andrei Rusu")
    open_ledger(page)
    expect(page.locator("#demo-bar")).to_contain_text("15.06.2026")
    expect(page.locator(".toast")).to_have_count(0)
