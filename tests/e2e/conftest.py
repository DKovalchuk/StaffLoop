"""Shared Playwright harness for the StaffLoop UI e2e pack.

The suite runs against a seeded demo application:

    make e2e-prepare
    BASE_URL=http://127.0.0.1:8000 make test-e2e

If ``BASE_URL`` is unset, every test is skipped (the compose smoke test keeps its own
skip guard). The suite never talks to the database directly; ``make e2e-prepare`` runs the
migrations and the demo seed/reset once before the run.
"""

from __future__ import annotations

import os
import re
from collections.abc import Iterator

import httpx
import pytest
from playwright.sync_api import Page, expect

BASE_URL = (os.getenv("BASE_URL") or "").rstrip("/")
pytestmark = pytest.mark.e2e


def _base_url() -> str:
    if not BASE_URL:
        pytest.skip("BASE_URL is not set; run against the e2e compose app")
    return BASE_URL


@pytest.fixture(scope="session")
def base_url() -> str:
    url = _base_url()
    response = httpx.get(f"{url}/auth/login", timeout=10)
    assert response.status_code == 200
    if "Cristina Borta" not in response.text:
        pytest.skip("demo seed is missing; run `make e2e-prepare` first")
    return url


@pytest.fixture(scope="session")
def browser_context_args(browser_context_args: dict[str, object]) -> dict[str, object]:
    return {
        **browser_context_args,
        "viewport": {"width": 1440, "height": 1000},
        "locale": "ru-RU",
        "timezone_id": "Europe/Chisinau",
        "reduced_motion": "reduce",
    }


@pytest.fixture
def mobile_page(browser, base_url: str) -> Iterator[Page]:
    context = browser.new_context(
        viewport={"width": 390, "height": 844},
        locale="ru-RU",
        timezone_id="Europe/Chisinau",
        reduced_motion="reduce",
    )
    page = context.new_page()
    try:
        yield page
    finally:
        context.close()


@pytest.fixture
def no_js_page(browser, base_url: str) -> Iterator[Page]:
    context = browser.new_context(
        viewport={"width": 1280, "height": 900},
        locale="ru-RU",
        timezone_id="Europe/Chisinau",
        java_script_enabled=False,
    )
    page = context.new_page()
    try:
        yield page
    finally:
        context.close()


# ---------------------------------------------------------------------------
# UI helpers
# ---------------------------------------------------------------------------


def login_as(page: Page, display_name: str) -> None:
    """Start fresh and use the demo persona switcher on P01."""
    page.context.clear_cookies()
    # Most tests assert Russian copy; the locale persistence tests opt out explicitly.
    page.context.add_cookies([{"name": "sl_locale", "value": "ru", "url": _base_url()}])
    page.goto(f"{_base_url()}/auth/login")
    persona = page.get_by_role("button", name=re.compile(rf"^{re.escape(display_name)}(?:\s|$)"))
    expect(persona).to_be_visible()
    persona.click()
    expect(page).to_have_url(re.compile(r"/me$"))
    expect(page.locator("#me-header")).to_be_visible()


def sign_out(page: Page) -> None:
    page.locator(".user-menu__summary").click()
    page.get_by_role("button", name=re.compile(r"^Выйти$")).click()
    expect(page).to_have_url(re.compile(r"/auth/login"))


def goto(page: Page, path: str) -> None:
    page.goto(f"{_base_url()}{path}")


def open_requests(page: Page, *, view: str | None = None) -> None:
    suffix = f"?view={view}" if view else ""
    goto(page, f"/me/requests{suffix}")
    expect(page.locator("h1")).to_have_text("Мои заявки")


def open_inbox(page: Page) -> None:
    goto(page, "/manager/inbox")
    expect(page.locator("h1")).to_have_text("Входящие руководителя")


def open_calendar(page: Page) -> None:
    goto(page, "/me/calendar")
    expect(page.locator("h1")).to_have_text("Мой календарь")


def open_team_calendar(page: Page) -> None:
    goto(page, "/manager/team-calendar")
    expect(page.locator("h1")).to_have_text("Календарь команды")


def open_ledger(page: Page) -> None:
    goto(page, "/demo/ledger")
    expect(page.locator("h1")).to_have_text("Автоматика и люди")


def create_leave(
    page: Page,
    *,
    start: str,
    end: str,
    absence_type: str = "annual",
    reason: str = "UI e2e request",
) -> str:
    """Submit the leave form and return the created request id from the result URL."""
    open_requests(page, view="leave")
    page.locator("#absence-type").select_option(absence_type)
    page.locator("#start-date").fill(start)
    page.locator("#end-date").fill(end)
    page.locator("#leave-reason").fill(reason)
    page.get_by_role("button", name="Проверить и отправить").click()
    expect(page).to_have_url(re.compile(r"/me/requests\?created=[0-9a-f-]+"))
    expect(page.locator("#request-result")).to_be_visible()
    match = re.search(r"created=([0-9a-f-]+)", page.url)
    assert match is not None
    return match.group(1)


def create_sick(
    page: Page,
    *,
    start: str,
    end: str,
    certificate: str = "MC-2026-9001",
    issued_on: str | None = None,
) -> str:
    open_requests(page, view="sick")
    page.locator("#sick-start").fill(start)
    page.locator("#sick-end").fill(end)
    page.locator("#cert-number").fill(certificate)
    page.locator("#cert-issued").fill(issued_on or start)
    page.locator("#cert-by").fill("Family doctor")
    page.get_by_role("button", name="Зафиксировать больничный").click()
    expect(page).to_have_url(re.compile(r"/me/requests\?created=[0-9a-f-]+"))
    expect(page.locator("#request-result")).to_be_visible()
    match = re.search(r"created=([0-9a-f-]+)", page.url)
    assert match is not None
    return match.group(1)


def request_number(result) -> str:
    return result.locator("code").first.inner_text().strip()


def assert_one_h1(page: Page) -> None:
    assert page.locator("h1").count() == 1


def assert_no_horizontal_overflow(page: Page) -> None:
    width = page.evaluate(
        "() => ({scroll: document.body.scrollWidth, client: document.body.clientWidth})"
    )
    assert width["scroll"] <= width["client"] + 1, width


def assert_visible_focus(page: Page) -> None:
    outline = page.evaluate(
        """() => {
            const el = document.activeElement;
            if (!el) return null;
            const s = getComputedStyle(el);
            return {tag: el.tagName, outline: s.outlineStyle, width: s.outlineWidth};
        }"""
    )
    assert outline is not None
    assert outline["outline"] != "none" or outline["width"] not in {"0px", ""}
