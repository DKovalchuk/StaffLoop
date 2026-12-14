"""AC-08: ru/ro/en catalogues, plurals and locale-aware formatting."""

from __future__ import annotations

import re

import pytest
from playwright.sync_api import Page, expect

from tests.e2e.conftest import _base_url, login_as

pytestmark = pytest.mark.e2e


def switch_locale(page: Page, locale: str) -> None:
    page.locator("#locale-select").select_option(locale)
    expect(page.locator("html")).to_have_attribute("lang", locale)
    page.wait_for_load_state("networkidle")


def test_romanian_cabinet_and_navigation(page: Page) -> None:
    login_as(page, "Cristina Borta")
    switch_locale(page, "ro")
    expect(page.locator("h1")).to_have_text(re.compile("Cristina, bună ziua"))
    nav = page.get_by_role("navigation", name="Navigare principală")
    expect(nav.get_by_role("link", name="Cererile mele")).to_be_visible()
    expect(nav.get_by_role("link", name="Calendarul meu")).to_be_visible()
    expect(page.locator(".user-menu__role")).to_have_text("Salariat")
    expect(page.locator("html")).to_have_attribute("lang", "ro")


def test_english_requests_and_calendar(page: Page) -> None:
    login_as(page, "Cristina Borta")
    switch_locale(page, "en")
    page.goto(f"{_base_url()}/me/requests?view=leave")
    expect(page.locator("h1")).to_have_text("My requests")
    expect(page.get_by_role("button", name="Check and submit")).to_be_visible()
    page.goto(f"{_base_url()}/me/calendar")
    expect(page.locator("h1")).to_have_text("My calendar")
    expect(page.locator("#calendar-title")).to_have_text("June 2026")


def test_romanian_plural_and_date_formatting(page: Page) -> None:
    login_as(page, "Cristina Borta")
    switch_locale(page, "ro")
    summary = page.locator("#requests-summary")
    expect(summary.locator(".card__meta")).to_have_text(
        re.compile(r"\d+ (cerere|cereri|de cereri)")
    )
    # Romanian date range uses the Romanian month name, not the English one.
    expect(summary).to_contain_text(re.compile(r"3–14 august 2026"))


def test_english_plural_uses_plural_form(page: Page) -> None:
    login_as(page, "Cristina Borta")
    switch_locale(page, "en")
    expect(page.locator("#requests-summary .card__meta")).to_have_text(re.compile(r"\d+ requests?"))


def test_manager_inbox_localizes_in_romanian(page: Page) -> None:
    login_as(page, "Dmitri Ceban")
    switch_locale(page, "ro")
    page.goto(f"{_base_url()}/manager/inbox")
    expect(page.locator("h1")).to_have_text("De soluționat")
    expect(page.get_by_role("button", name="Salvează decizia")).to_be_visible()


def test_demo_ledger_localizes_in_english(page: Page) -> None:
    login_as(page, "Andrei Rusu")
    switch_locale(page, "en")
    page.goto(f"{_base_url()}/demo/ledger")
    expect(page.locator("h1")).to_have_text("Automation and humans")
    expect(page.get_by_role("heading", name="Demo users")).to_be_visible()


def test_no_raw_catalogue_keys_are_visible(page: Page) -> None:
    login_as(page, "Andrei Rusu")
    for locale in ("ru", "ro", "en"):
        switch_locale(page, locale)
        for path in (
            "/me",
            "/me/profile",
            "/directory",
            "/me/requests",
            "/me/calendar",
            "/me/payroll",
            "/me/growth",
            "/company/events",
            "/manager/inbox",
            "/demo/ledger",
        ):
            page.goto(f"{_base_url()}{path}")
            text = page.locator("body").inner_text()
            assert not re.search(
                r"\b(?:nav|requests|cabinet|manager|demo|auth|common|offline|status|role)\.[a-z_]+\b",
                text,
            ), (locale, path)


def test_unknown_locale_is_rejected_and_does_not_switch(page: Page) -> None:
    login_as(page, "Cristina Borta")
    response = page.goto(f"{_base_url()}/me?lang=de")
    assert response is not None and response.status == 422
    expect(page.locator("h1")).to_have_text("Проверьте данные")
    expect(page.locator("html")).to_have_attribute("lang", "ru")
