"""Shared layout and navigation quality checks for the redesigned UI."""

from __future__ import annotations

import re

import pytest
from playwright.sync_api import Page, expect

from tests.e2e.conftest import (
    assert_no_horizontal_overflow,
    goto,
    login_as,
)

pytestmark = pytest.mark.e2e


def _section_gaps(page: Page) -> list[dict[str, object]]:
    return page.evaluate(
        """() => {
            const gaps = [];
            for (const stack of document.querySelectorAll('.page-stack')) {
                const children = [...stack.children].filter(
                    (el) => el.getClientRects().length > 0
                );
                for (let i = 1; i < children.length; i += 1) {
                    const prev = children[i - 1].getBoundingClientRect();
                    const cur = children[i].getBoundingClientRect();
                    gaps.push({
                        previous: children[i - 1].className || children[i - 1].id,
                        current: children[i].className || children[i].id,
                        gap: cur.top - prev.bottom,
                    });
                }
            }
            return gaps;
        }"""
    )


def assert_page_rhythm(page: Page) -> None:
    gaps = _section_gaps(page)
    assert gaps, f"no page-stack sections on {page.url}"
    for item in gaps:
        assert item["gap"] >= 8, item
    assert page.locator("h1").count() == 1
    assert_no_horizontal_overflow(page)


def test_employee_pages_have_consistent_rhythm(page: Page) -> None:
    login_as(page, "Cristina Borta")
    for path in (
        "/me",
        "/me/requests",
        "/me/requests?view=leave",
        "/me/calendar",
        "/me/profile",
        "/directory",
    ):
        goto(page, path)
        assert_page_rhythm(page)
    assert page.locator("h1").count() == 1


def test_manager_pages_have_consistent_rhythm(page: Page) -> None:
    login_as(page, "Andrei Rusu")
    for path in (
        "/manager/inbox",
        "/hr/offboarding",
        "/hr/requisitions",
        "/hr/candidates",
        "/company/overview",
    ):
        goto(page, path)
        assert_page_rhythm(page)
    assert page.locator("h1").count() == 1


def test_mobile_pages_have_consistent_rhythm(mobile_page: Page) -> None:
    login_as(mobile_page, "Cristina Borta")
    for path in ("/me", "/me/requests", "/me/requests?view=sick", "/me/calendar"):
        goto(mobile_page, path)
        assert_page_rhythm(mobile_page)
    assert mobile_page.locator("main").count() == 1


def test_mobile_navigation_is_a_grouped_disclosure(mobile_page: Page) -> None:
    login_as(mobile_page, "Cristina Borta")
    expect(mobile_page.locator(".sidebar--desktop")).to_be_hidden()
    toggle = mobile_page.locator(".mobile-nav__toggle")
    expect(toggle).to_be_visible()
    toggle.click()
    nav = mobile_page.get_by_role("navigation", name="Основная навигация")
    expect(nav).to_be_visible()
    for label in ("Обзор", "Мои заявки", "Мой календарь", "Люди"):
        expect(nav.get_by_role("link", name=label)).to_be_visible()
    nav.get_by_role("link", name="Мои заявки").click()
    expect(mobile_page.locator("h1")).to_have_text("Мои заявки")
    expect(mobile_page.locator(".mobile-nav")).not_to_have_attribute("open", "")


def test_unknown_view_falls_back_to_history(page: Page) -> None:
    login_as(page, "Cristina Borta")
    goto(page, "/me/requests?view=not-a-view")
    expect(page.locator("#requests-list")).to_be_visible()
    expect(page.locator("#new")).to_have_count(0)


def test_request_form_view_survives_validation_and_is_shareable(page: Page) -> None:
    login_as(page, "Cristina Borta")
    goto(page, "/me/requests?view=leave")
    expect(page.locator("#new")).to_be_visible()
    page.locator("#start-date").fill("2026-08-13")
    page.locator("#end-date").fill("2026-08-12")
    page.get_by_role("button", name="Проверить и отправить").click()
    expect(page.locator("#requests-form-errors")).to_be_visible()
    expect(page.locator("#new")).to_be_visible()
    expect(page.locator("#requests-list")).to_have_count(0)
    expect(page.get_by_role("link", name="Назад")).to_be_visible()


def test_hiring_uses_focused_views_and_compact_empty_stages(page: Page) -> None:
    login_as(page, "Andrei Rusu")
    goto(page, "/hr/candidates")
    expect(page.locator("#candidates-board")).to_be_visible()
    expect(page.locator(".candidate-stages")).to_be_visible()
    hidden_columns = page.locator(
        '.candidate-column[hidden], [data-testid="candidate-column-rejected"][hidden]'
    )
    expect(hidden_columns.first).to_be_hidden()
    expect(page.locator(".candidate-column:not([hidden])")).to_have_count(2)
    expect(page.locator('[data-testid="candidate-column-rejected"]')).to_be_visible()
    page.get_by_role("link", name="Новый кандидат").click()
    expect(page).to_have_url(re.compile(r"/hr/candidates\?view=create"))
    expect(page.locator("#candidate-form")).to_be_visible()
    expect(page.locator("#candidates-board")).to_be_hidden()
    goto(page, "/hr/requisitions")
    expect(page.locator("#requisitions-list")).to_be_visible()
    expect(page.locator("#requisition-wizard")).to_have_count(0)
    page.get_by_role("link", name="Создать заявку на подбор").click()
    expect(page).to_have_url(re.compile(r"/hr/requisitions\?view=create"))
    expect(page.locator("#requisition-wizard")).to_be_visible()
    expect(page.locator("#requisitions-list")).to_have_count(0)


def test_offboarding_focuses_a_case_and_opens_one_task_form(page: Page) -> None:
    login_as(page, "Andrei Rusu")
    goto(page, "/hr/offboarding")
    expect(page.locator("#offboarding-list")).to_be_visible()
    expect(page.locator("#offboarding-case")).to_have_count(0)
    page.locator('tr[data-testid^="offboarding-row-"]').first.get_by_role(
        "link", name="Открыть"
    ).click()
    expect(page.locator("#offboarding-case")).to_be_visible()
    expect(page.locator("#offboarding-list")).to_have_count(0)
    expect(page.get_by_role("link", name="Назад")).to_be_visible()
    expect(page.locator("details.task-disclosure[open]")).to_have_count(1)
