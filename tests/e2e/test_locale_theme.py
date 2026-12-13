"""Language switching (instant + persisted) and the light/dark theme."""

from __future__ import annotations

import re

import pytest
from playwright.sync_api import Page, expect

from tests.e2e.conftest import _base_url, login_as

pytestmark = pytest.mark.e2e


def _switch(page: Page, locale: str) -> None:
    page.locator("#locale-select").select_option(locale)
    expect(page.locator("html")).to_have_attribute("lang", locale)
    page.wait_for_load_state("networkidle")


def test_language_changes_on_select_without_apply(page: Page) -> None:
    login_as(page, "Cristina Borta")
    expect(page.locator(".locale__submit")).to_be_hidden()
    _switch(page, "ro")
    expect(page.locator("h1")).to_have_text(re.compile("Cristina, bună ziua"))
    assert page.evaluate("localStorage.getItem('staffloop.locale')") == "ro"
    assert page.evaluate("document.documentElement.lang") == "ro"


def test_language_choice_is_persisted_on_the_server(page: Page) -> None:
    login_as(page, "Olga Bejan")
    _switch(page, "en")
    expect(page.locator("h1")).to_have_text("Olga, good afternoon")
    # A fresh browser profile has no cookie and no localStorage; the DB preference wins.
    context = page.context.browser.new_context(locale="ru-RU")
    other = context.new_page()
    other.goto(f"{_base_url()}/auth/login")
    expect(other.locator("html")).to_have_attribute("lang", "ru")
    other.get_by_role("button", name=re.compile("^Olga Bejan")).click()
    expect(other).to_have_url(re.compile(r"/me$"))
    expect(other.locator("html")).to_have_attribute("lang", "en")
    expect(other.locator("h1")).to_have_text("Olga, good afternoon")
    context.close()
    # Leave the demo fixture in the default language for the remaining suite.
    _switch(page, "ru")


def test_anonymous_language_choice_uses_local_storage(page: Page) -> None:
    context = page.context.browser.new_context(locale="ru-RU")
    guest = context.new_page()
    guest.goto(f"{_base_url()}/auth/login")
    guest.locator("#locale-select").select_option("en")
    expect(guest.locator("html")).to_have_attribute("lang", "en")
    assert guest.evaluate("localStorage.getItem('staffloop.locale')") == "en"
    guest.reload()
    expect(guest.locator("html")).to_have_attribute("lang", "en")
    expect(guest.locator("h1")).to_have_text("Sign in")
    context.close()


def test_theme_toggle_persists_and_updates_accessibility_state(page: Page) -> None:
    login_as(page, "Cristina Borta")
    toggle = page.locator("[data-theme-toggle]").first
    expect(page.locator("html")).to_have_attribute("data-theme", "light")
    expect(toggle).to_have_attribute("aria-pressed", "false")
    toggle.click()
    expect(page.locator("html")).to_have_attribute("data-theme", "dark")
    expect(toggle).to_have_attribute("aria-pressed", "true")
    expect(toggle).to_have_attribute("aria-label", "Светлая тема")
    assert page.evaluate("localStorage.getItem('staffloop.theme')") == "dark"
    assert page.evaluate("getComputedStyle(document.documentElement).colorScheme") == "dark"
    page.reload()
    expect(page.locator("html")).to_have_attribute("data-theme", "dark")
    page.goto(f"{_base_url()}/me/requests")
    expect(page.locator("html")).to_have_attribute("data-theme", "dark")
    page.locator("[data-theme-toggle]").first.click()
    expect(page.locator("html")).to_have_attribute("data-theme", "light")


def test_theme_toggle_works_on_sign_in_page(page: Page) -> None:
    page.goto(f"{_base_url()}/auth/login")
    toggle = page.locator("[data-theme-toggle]").first
    toggle.click()
    expect(page.locator("html")).to_have_attribute("data-theme", "dark")
    page.reload()
    expect(page.locator("html")).to_have_attribute("data-theme", "dark")
    expect(page.locator("h1")).to_have_text("Вход в систему")


def test_dark_theme_contrast_on_key_surfaces(page: Page) -> None:
    login_as(page, "Cristina Borta")
    page.locator("[data-theme-toggle]").first.click()
    failures = page.evaluate(
        """() => {
            const parse = (c) => {
                const m = c.match(/rgba?\\(([^)]+)\\)/);
                if (!m) return null;
                const p = m[1].split(',').map(x => parseFloat(x.trim()));
                return {r:p[0], g:p[1], b:p[2], a:p.length > 3 ? p[3] : 1};
            };
            const blend = (fg, bg) => ({
                r: fg.r * fg.a + bg.r * (1 - fg.a),
                g: fg.g * fg.a + bg.g * (1 - fg.a),
                b: fg.b * fg.a + bg.b * (1 - fg.a),
            });
            const lum = (c) => {
                const s = [c.r, c.g, c.b].map(v => {
                    v /= 255;
                    return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4);
                });
                return 0.2126 * s[0] + 0.7152 * s[1] + 0.0722 * s[2];
            };
            const contrast = (a, b) => {
                const l1 = lum(a), l2 = lum(b);
                return (Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05);
            };
            const failures = [];
            const selectors = ['.page-lead', '.field__hint', '.muted', '.sidebar__link', '.ws-stat__label', '.person-card__role'];
            for (const sel of selectors) {
                for (const el of document.querySelectorAll(sel)) {
                    if (!el.offsetParent || !el.innerText.trim()) continue;
                    const fg = parse(getComputedStyle(el).color);
                    if (!fg) continue;
                    let node = el, bg = null;
                    while (node && !bg) {
                        const c = parse(getComputedStyle(node).backgroundColor);
                        if (c && c.a > 0.9) bg = c;
                        node = node.parentElement;
                    }
                    if (!bg) bg = {r:13,g:21,b:18,a:1};
                    const ratio = contrast(blend(fg, bg), bg);
                    if (ratio < 4.5) failures.push({sel, ratio: Math.round(ratio * 100) / 100, text: el.innerText.trim().slice(0, 30)});
                }
            }
            return failures;
        }"""
    )
    assert failures == [], failures


def test_theme_and_locale_controls_are_labelled(page: Page) -> None:
    login_as(page, "Cristina Borta")
    toggle = page.locator("[data-theme-toggle]").first
    expect(toggle).to_have_attribute("aria-label", re.compile(".+"))
    expect(page.get_by_label("Язык")).to_be_visible()


def test_locale_switch_has_a_no_javascript_fallback(no_js_page: Page) -> None:
    page = no_js_page
    login_as(page, "Cristina Borta")
    expect(page.locator(".locale__submit")).to_be_visible()
    page.locator("#locale-select").select_option("ro")
    page.locator(".locale__submit").click()
    expect(page.locator("html")).to_have_attribute("lang", "ro")
    expect(page.locator("h1")).to_have_text(re.compile("Cristina, bună ziua"))


def test_system_dark_preference_is_respected(page: Page) -> None:
    context = page.context.browser.new_context(locale="ru-RU", color_scheme="dark")
    dark = context.new_page()
    dark.goto(f"{_base_url()}/auth/login")
    expect(dark.locator("html")).to_have_attribute("data-theme", "dark")
    context.close()


def test_error_page_honors_the_stored_theme(page: Page) -> None:
    login_as(page, "Cristina Borta")
    page.locator("[data-theme-toggle]").first.click()
    response = page.goto(f"{_base_url()}/missing-page-theme")
    assert response is not None and response.status == 404
    expect(page.locator("html")).to_have_attribute("data-theme", "dark")
    expect(page.locator("h1")).to_have_text("Не найдено")
