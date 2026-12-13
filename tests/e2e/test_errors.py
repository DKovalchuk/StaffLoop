"""Error contracts: 403, 404, 422 and 429 pages remain usable and informative."""

from __future__ import annotations

import uuid

import pytest
from playwright.sync_api import Page, expect

from tests.e2e.conftest import _base_url, login_as

pytestmark = pytest.mark.e2e


def test_unknown_path_renders_404_with_request_id_and_back_link(page: Page) -> None:
    login_as(page, "Cristina Borta")
    response = page.goto(f"{_base_url()}/definitely-not-a-page")
    assert response is not None and response.status == 404
    expect(page.locator("h1")).to_have_text("Не найдено")
    expect(page.get_by_text("Объект не найден или недоступен.")).to_be_visible()
    expect(page.get_by_text("Код запроса")).to_be_visible()
    expect(page.get_by_role("link", name="Кабинет")).to_have_attribute("href", "/me")


def test_employee_team_calendar_403_page_has_back_link(page: Page) -> None:
    login_as(page, "Cristina Borta")
    response = page.goto(f"{_base_url()}/manager/team-calendar")
    assert response is not None and response.status == 403
    expect(page.locator("h1")).to_have_text("Недостаточно прав")
    expect(page.get_by_role("link", name="Кабинет")).to_have_attribute("href", "/me")


def test_invalid_month_422_page_does_not_leak_a_traceback(page: Page) -> None:
    login_as(page, "Cristina Borta")
    response = page.goto(f"{_base_url()}/me/calendar?month=2026-99")
    assert response is not None and response.status == 422
    expect(page.locator("h1")).to_have_text("Проверьте данные")
    assert "Traceback" not in page.content()
    assert "SELECT " not in page.content()


def test_404_is_localized_after_switching_locale(page: Page) -> None:
    login_as(page, "Cristina Borta")
    page.locator("#locale-select").select_option("ro")
    page.locator("form.locale button[type=submit]").first.click()
    expect(page.locator("html")).to_have_attribute("lang", "ro")
    response = page.goto(f"{_base_url()}/missing-after-locale-switch")
    assert response is not None and response.status == 404
    expect(page.locator("h1")).to_have_text("Nu a fost găsit")


def test_login_rate_limit_renders_429(page: Page) -> None:
    email = f"rate-{uuid.uuid4().hex[:10]}@example.invalid"
    page.goto(f"{_base_url()}/auth/login")
    status = 0
    for _ in range(7):
        page.get_by_label("Электронная почта").fill(email)
        page.get_by_label("Пароль").fill("wrong-password")
        with page.expect_navigation() as navigation:
            page.get_by_role("button", name="Войти").click()
        assert navigation.value is not None
        status = navigation.value.status
        if status == 429:
            break
    assert status == 429, status
    expect(page.get_by_role("alert")).to_contain_text("Слишком много попыток")


def test_error_page_has_one_h1_and_usable_navigation(page: Page) -> None:
    login_as(page, "Cristina Borta")
    page.goto(f"{_base_url()}/missing-page-xyz")
    assert page.locator("h1").count() == 1
    expect(page.locator(".error-card")).to_be_visible()
    expect(page.get_by_role("link", name="Кабинет")).to_be_visible()
