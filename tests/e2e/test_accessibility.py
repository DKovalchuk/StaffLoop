"""Accessibility and responsive UX checks across the T07 page set."""

from __future__ import annotations

import pytest
from playwright.sync_api import Page, expect

from tests.e2e.conftest import (
    _base_url,
    assert_no_horizontal_overflow,
    create_leave,
    login_as,
)

pytestmark = pytest.mark.e2e


def assert_page_a11y(page: Page, *, auth: bool = True) -> None:
    assert page.locator("h1").count() == 1, page.url
    assert page.locator("main").count() == 1, page.url
    if auth:
        assert page.locator("nav[aria-label]").count() >= 1, page.url
    duplicate_ids = page.evaluate(
        """() => {
            const seen = new Set(); const dup = [];
            document.querySelectorAll('[id]').forEach(el => {
                if (seen.has(el.id)) dup.push(el.id); else seen.add(el.id);
            });
            return dup;
        }"""
    )
    assert duplicate_ids == [], (page.url, duplicate_ids)
    unlabeled = page.evaluate(
        """() => {
            const bad = [];
            document.querySelectorAll('input:not([type=hidden]), select, textarea').forEach(el => {
                if (el.offsetParent === null && el.getClientRects().length === 0) return;
                const labelled = (el.labels && el.labels.length > 0) ||
                    el.getAttribute('aria-label') || el.getAttribute('aria-labelledby') ||
                    el.getAttribute('title');
                if (!labelled) bad.push(el.id || el.name || el.tagName);
            });
            return bad;
        }"""
    )
    assert unlabeled == [], (page.url, unlabeled)
    missing_alt = page.evaluate(
        "() => [...document.images].filter(i => !i.hasAttribute('alt')).length"
    )
    assert missing_alt == 0, page.url
    nameless_buttons = page.evaluate(
        """() => [...document.querySelectorAll('button')].filter(el => {
            if (el.offsetParent === null) return false;
            return !(el.textContent.trim() || el.getAttribute('aria-label') || el.title);
        }).length"""
    )
    assert nameless_buttons == 0, page.url


def test_login_page_accessibility(page: Page) -> None:
    page.goto(f"{_base_url()}/auth/login")
    assert_page_a11y(page, auth=False)
    expect(page.get_by_label("Электронная почта")).to_be_visible()
    expect(page.get_by_label("Пароль")).to_be_visible()


def test_employee_pages_accessibility(page: Page) -> None:
    login_as(page, "Cristina Borta")
    for path in ("/me", "/me/requests", "/me/calendar"):
        page.goto(f"{_base_url()}{path}")
        assert_page_a11y(page)
        assert page.locator("h1").count() == 1


def test_manager_inbox_accessibility(page: Page) -> None:
    login_as(page, "Dmitri Ceban")
    page.goto(f"{_base_url()}/manager/inbox")
    assert_page_a11y(page)
    for select in page.locator("article.inbox-item select").all():
        assert select.get_attribute("id")
        assert select.evaluate("el => el.labels.length > 0")


def test_trace_viewer_accessibility(page: Page) -> None:
    login_as(page, "Irina Cazacu")
    request_id = create_leave(page, start="2026-09-07", end="2026-09-09")
    page.goto(f"{_base_url()}/requests/{request_id}/trace")
    assert_page_a11y(page)
    assert page.locator("h1").count() == 1


def test_demo_ledger_accessibility(page: Page) -> None:
    login_as(page, "Andrei Rusu")
    page.goto(f"{_base_url()}/demo/ledger")
    assert_page_a11y(page)
    assert page.locator("h1").count() == 1


def test_invalid_form_focuses_the_error_summary(page: Page) -> None:
    login_as(page, "Cristina Borta")
    page.goto(f"{_base_url()}/me/requests?view=leave")
    page.locator("#start-date").fill("2026-08-13")
    page.locator("#end-date").fill("2026-08-12")
    page.get_by_role("button", name="Проверить и отправить").click()
    summary = page.locator("#requests-form-errors")
    expect(summary).to_be_visible()
    expect(summary).to_be_focused()


def test_skip_link_is_visible_on_focus_and_reaches_main(page: Page) -> None:
    login_as(page, "Cristina Borta")
    page.keyboard.press("Tab")
    skip = page.get_by_role("link", name="Перейти к содержимому")
    expect(skip).to_be_focused()
    expect(skip).to_be_visible()
    skip.press("Enter")
    expect(page.locator("main")).to_be_focused()


def test_mobile_cabinet_and_requests_have_no_horizontal_overflow(mobile_page: Page) -> None:
    login_as(mobile_page, "Cristina Borta")
    assert_no_horizontal_overflow(mobile_page)
    mobile_page.goto(f"{_base_url()}/me/requests")
    assert_no_horizontal_overflow(mobile_page)
    mobile_page.goto(f"{_base_url()}/me/calendar")
    assert_no_horizontal_overflow(mobile_page)
    assert mobile_page.locator("main").count() == 1


def test_mobile_navigation_remains_available(mobile_page: Page) -> None:
    login_as(mobile_page, "Cristina Borta")
    mobile_page.locator(".mobile-nav__toggle").click()
    nav = mobile_page.get_by_role("navigation", name="Основная навигация")
    expect(nav).to_be_visible()
    expect(nav.get_by_role("link", name="Мои заявки")).to_be_visible()


def test_key_contrast_ratios_are_at_least_4_5(page: Page) -> None:
    login_as(page, "Cristina Borta")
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
            const result = [];
            const selectors = ['.page-lead', '.field__hint', '.muted', '.nav__link', '.btn--primary', '.chip'];
            for (const sel of selectors) {
                for (const el of document.querySelectorAll(sel)) {
                    if (!el.offsetParent || !el.innerText.trim()) continue;
                    const fg = parse(getComputedStyle(el).color);
                    if (!fg) continue;
                    let node = el, bg = null;
                    while (node && !bg) {
                        const candidate = parse(getComputedStyle(node).backgroundColor);
                        if (candidate && candidate.a > 0.9) bg = candidate;
                        node = node.parentElement;
                    }
                    if (!bg) bg = {r:255,g:255,b:255,a:1};
                    const ratio = contrast(blend(fg, bg), bg);
                    if (ratio < 4.5) result.push({sel, ratio: Math.round(ratio * 100) / 100, text: el.innerText.trim().slice(0, 40)});
                }
            }
            return result;
        }"""
    )
    assert failures == [], failures


def test_workspace_pages_have_one_h1_and_accessible_controls(page: Page) -> None:
    login_as(page, "Cristina Borta")
    for path in (
        "/me/profile",
        "/directory",
        "/directory/cristina-borta",
        "/me/payroll",
        "/me/growth",
        "/me/schedule",
        "/company/events",
    ):
        page.goto(f"{_base_url()}{path}")
        assert_page_a11y(page)
        assert page.locator("h1").count() == 1, path


def test_workspace_pages_have_no_mobile_horizontal_overflow(mobile_page: Page) -> None:
    login_as(mobile_page, "Cristina Borta")
    for path in ("/me/profile", "/directory", "/me/payroll", "/me/growth", "/company/events"):
        mobile_page.goto(f"{_base_url()}{path}")
        assert_no_horizontal_overflow(mobile_page)
        assert mobile_page.locator("main").count() == 1


def test_dark_theme_workspace_is_accessible(page: Page) -> None:
    login_as(page, "Cristina Borta")
    page.locator("[data-theme-toggle]").first.click()
    page.goto(f"{_base_url()}/directory")
    assert_page_a11y(page)
    expect(page.locator("html")).to_have_attribute("data-theme", "dark")
