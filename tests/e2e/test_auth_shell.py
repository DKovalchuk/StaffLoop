"""P01 sign-in, shell navigation, role switcher and locale switcher (AC-06/AC-08)."""

from __future__ import annotations

import re

import pytest
from playwright.sync_api import Page, expect

from tests.e2e.conftest import (
    _base_url,
    assert_no_horizontal_overflow,
    assert_one_h1,
    goto,
    login_as,
    sign_out,
)

pytestmark = pytest.mark.e2e


def test_sign_in_page_has_password_form_and_personas(page: Page) -> None:
    page.goto(f"{_base_url()}/auth/login")
    expect(page).to_have_title(re.compile("Вход"))
    expect(page.locator("h1")).to_have_text("Вход в систему")
    expect(page.get_by_label("Электронная почта")).to_be_visible()
    expect(page.get_by_label("Пароль")).to_be_visible()
    expect(page.get_by_role("button", name="Войти")).to_be_visible()
    expect(page.get_by_role("button", name=re.compile("^Cristina Borta"))).to_be_visible()
    assert_one_h1(page)


def test_disabled_hr_persona_is_not_selectable(page: Page) -> None:
    page.goto(f"{_base_url()}/auth/login")
    hr = page.get_by_role("button", name=re.compile("^Maria Ionescu"))
    expect(hr).to_be_disabled()
    assert "Учётная запись отключена" in hr.inner_text()


def test_demo_login_opens_the_cabinet(page: Page) -> None:
    login_as(page, "Cristina Borta")
    expect(page.locator(".user-menu__name")).to_have_text("Cristina Borta")
    expect(page.locator(".user-menu__role")).to_have_text("Сотрудник")
    expect(page.locator(".identity__title")).to_have_text("Cristina Borta")
    expect(page.get_by_role("link", name="Кабинет")).to_have_attribute("aria-current", "page")


def test_wrong_password_is_generic_and_stays_on_sign_in(page: Page) -> None:
    page.goto(f"{_base_url()}/auth/login")
    page.get_by_label("Электронная почта").fill("nobody@example.invalid")
    page.get_by_label("Пароль").fill("definitely-wrong")
    page.get_by_role("button", name="Войти").click()
    expect(page.get_by_role("alert")).to_contain_text("Неверная почта или пароль")
    expect(page).to_have_url(re.compile(r"/auth/login"))


def test_sign_out_returns_to_sign_in_with_flash(page: Page) -> None:
    login_as(page, "Cristina Borta")
    sign_out(page)
    expect(page.locator(".toast")).to_contain_text("Вы вышли из системы")
    expect(page.get_by_role("button", name=re.compile("^Cristina Borta"))).to_be_visible()


def test_anonymous_cabinet_redirects_to_sign_in_with_next(page: Page) -> None:
    page.context.clear_cookies()
    response = page.goto(f"{_base_url()}/me")
    assert response is not None
    expect(page).to_have_url(re.compile(r"/auth/login\?next="))
    expect(page.locator("h1")).to_have_text("Вход в систему")


def test_employee_navigation_excludes_manager_pages(page: Page) -> None:
    login_as(page, "Cristina Borta")
    nav = page.get_by_role("navigation", name="Основная навигация")
    expect(nav.get_by_role("link", name="Кабинет")).to_be_visible()
    expect(nav.get_by_role("link", name="Мои заявки")).to_be_visible()
    expect(nav.get_by_role("link", name="Мой календарь")).to_be_visible()
    expect(nav.get_by_role("link", name="Входящие")).to_have_count(0)
    expect(nav.get_by_role("link", name="Календарь команды")).to_have_count(0)


def test_manager_navigation_includes_inbox_and_team_calendar(page: Page) -> None:
    login_as(page, "Dmitri Ceban")
    nav = page.get_by_role("navigation", name="Основная навигация")
    expect(nav.get_by_role("link", name="Входящие")).to_be_visible()
    expect(nav.get_by_role("link", name="Календарь команды")).to_be_visible()
    nav.get_by_role("link", name="Входящие").click()
    expect(page.locator("h1")).to_have_text("Входящие руководителя")
    expect(nav.get_by_role("link", name="Входящие")).to_have_attribute("aria-current", "page")


def test_director_sees_demo_ledger_and_shell_switcher(page: Page) -> None:
    login_as(page, "Andrei Rusu")
    expect(page.locator("#demo-bar")).to_be_visible()
    expect(page.locator("#demo-bar")).to_contain_text("Демо ·")
    expect(page.locator(".demo-switcher summary")).to_be_visible()
    nav = page.get_by_role("navigation", name="Основная навигация")
    expect(nav.get_by_role("link", name="Журнал демо")).to_be_visible()


def test_shell_role_switcher_switches_persona(page: Page) -> None:
    login_as(page, "Andrei Rusu")
    page.locator(".demo-switcher summary").click()
    option = page.locator("#demo-user option", has_text="Cristina Borta").first
    page.locator("#demo-user").select_option(option.get_attribute("value") or "")
    page.get_by_role("button", name="Войти").click()
    expect(page).to_have_url(re.compile(r"/me$"))
    expect(page.locator(".user-menu__name")).to_have_text("Cristina Borta")


def test_locale_switcher_changes_language_and_preserves_page(page: Page) -> None:
    login_as(page, "Cristina Borta")
    page.locator("#locale-select").select_option("ro")
    page.locator("form.locale button[type=submit]").first.click()
    expect(page).to_have_url(re.compile(r"/me\?lang=ro"))
    expect(page.locator("html")).to_have_attribute("lang", "ro")
    expect(page.locator("h1")).to_have_text("Cabinet")
    expect(page.locator(".user-menu__role")).to_have_text("Salariat")


def test_locale_switch_is_persisted_in_cookie(page: Page) -> None:
    login_as(page, "Cristina Borta")
    page.locator("#locale-select").select_option("en")
    page.locator("form.locale button[type=submit]").first.click()
    expect(page.locator("html")).to_have_attribute("lang", "en")
    page.goto(f"{_base_url()}/me")
    expect(page.locator("html")).to_have_attribute("lang", "en")
    expect(page.locator("h1")).to_have_text("Cabinet")


def test_unknown_locale_shows_localized_422_page(page: Page) -> None:
    login_as(page, "Cristina Borta")
    response = page.goto(f"{_base_url()}/me?lang=de")
    assert response is not None and response.status == 422
    expect(page.locator("h1")).to_have_text("Проверьте данные")
    expect(page.get_by_text("Поддерживаются языки ru, ro и en.")).to_be_visible()


def test_skip_link_is_first_focusable_and_targets_main(page: Page) -> None:
    login_as(page, "Cristina Borta")
    page.keyboard.press("Tab")
    skip = page.get_by_role("link", name="Перейти к содержимому")
    expect(skip).to_be_focused()
    skip.press("Enter")
    expect(page.locator("main")).to_be_focused()


def test_shell_has_no_horizontal_overflow(page: Page) -> None:
    login_as(page, "Cristina Borta")
    assert_no_horizontal_overflow(page)
    goto(page, "/me/requests")
    assert_no_horizontal_overflow(page)
    goto(page, "/me/calendar")
    assert_no_horizontal_overflow(page)
    assert page.locator("main").count() == 1
