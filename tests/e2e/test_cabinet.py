"""P02 employee cabinet: identity, balances, empty states and quick actions."""

from __future__ import annotations

import re

import pytest
from playwright.sync_api import Page, expect

from tests.e2e.conftest import goto, login_as

pytestmark = pytest.mark.e2e


def test_cabinet_renders_identity_and_balances(page: Page) -> None:
    login_as(page, "Cristina Borta")
    expect(page.locator("#me-header")).to_be_visible()
    expect(page.locator(".identity__title")).to_have_text("Cristina Borta")
    expect(page.get_by_text("HR & Admin")).to_be_visible()
    expect(page.locator("#balance")).to_be_visible()
    annual = page.locator(".balance").filter(has_text="Ежегодный отпуск")
    expect(annual).to_be_visible()
    expect(annual.locator(".balance__value")).to_have_text("14")
    expect(annual).to_contain_text("Осталось 14 дней")
    expect(page.locator(".balance").filter(has_text="Больничный")).to_be_visible()
    expect(page.locator(".balance").filter(has_text="Больничный")).to_contain_text("0")


def test_cabinet_renders_empty_upcoming_state(page: Page) -> None:
    login_as(page, "Tatiana Lupu")
    expect(page.locator("#upcoming")).to_contain_text("Ближайших отсутствий нет")
    expect(page.locator("#upcoming")).to_contain_text("Создайте заявку на отпуск")
    expect(page.locator("#pending-docs")).to_have_count(0)


def test_cabinet_shows_request_summary_and_full_count(page: Page) -> None:
    login_as(page, "Cristina Borta")
    summary = page.locator("#requests-summary")
    expect(summary).to_contain_text("Мои заявки")
    expect(summary).to_contain_text("На согласовании у директора")
    expect(summary.locator(".card__meta")).to_have_text(re.compile(r"\d+ заявк"))
    # The seeded request has no stored DecisionTrace yet, so no dead trace link is rendered.
    assert summary.locator('a[href*="/trace"]').count() == 0


def test_cabinet_quick_actions_navigate_to_requests(page: Page) -> None:
    login_as(page, "Cristina Borta")
    page.locator("#quick-actions").get_by_role("link", name="Запросить отпуск").click()
    expect(page).to_have_url(re.compile(r"/me/requests\?view=leave"))
    expect(page.locator("#new")).to_be_visible()
    expect(page.locator("#requests-list")).to_have_count(0)
    goto(page, "/me")
    page.locator("#quick-actions").get_by_role("link", name="Сообщить о больничном").click()
    expect(page).to_have_url(re.compile(r"/me/requests\?view=sick"))
    expect(page.locator("#sick")).to_be_visible()


def test_cabinet_has_no_mock_controls(page: Page) -> None:
    login_as(page, "Cristina Borta")
    expect(page.locator("button[disabled]")).to_have_count(0)
    expect(page.locator(".chip--mock")).to_have_count(0)


def test_owner_cabinet_has_no_employee_regions(page: Page) -> None:
    login_as(page, "Elena Popescu")
    expect(page.locator(".identity__notice")).to_have_count(1)
    expect(page.locator(".identity__notice")).to_contain_text(
        "У этой учётной записи нет карточки сотрудника"
    )
    expect(page.locator("#balance")).to_have_count(0)
    expect(page.locator("#quick-actions")).to_have_count(0)
    expect(page.get_by_role("link", name="Запросить отпуск")).to_have_count(0)
    expect(
        page.get_by_role("navigation", name="Основная навигация").get_by_role(
            "link", name="Мои заявки"
        )
    ).to_have_count(0)


def test_accountant_cabinet_renders_balances(page: Page) -> None:
    login_as(page, "Olga Bejan")
    expect(page.locator(".user-menu__role")).to_have_text("Бухгалтер")
    expect(page.locator("#balance")).to_be_visible()
    expect(page.locator(".balance").filter(has_text="Ежегодный отпуск")).to_contain_text("Осталось")


def test_cabinet_page_has_one_h1_and_main_landmark(page: Page) -> None:
    login_as(page, "Cristina Borta")
    assert page.locator("h1").count() == 1
    assert page.locator("main").count() == 1
    assert page.locator("main#main-content").is_visible()


def test_cabinet_balance_progress_is_accessible(page: Page) -> None:
    login_as(page, "Cristina Borta")
    meters = page.locator("progress.meter")
    assert meters.count() >= 2
    for index in range(meters.count()):
        expect(meters.nth(index)).to_have_attribute("aria-label", re.compile(".+"))
