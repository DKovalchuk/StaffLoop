"""P04/P06 calendars: month grid, holidays, HTMX navigation and team heatmap."""

from __future__ import annotations

import re

import pytest
from playwright.sync_api import Page, expect

from tests.e2e.conftest import (
    _base_url,
    assert_no_horizontal_overflow,
    login_as,
    open_calendar,
    open_team_calendar,
)

pytestmark = pytest.mark.e2e


def test_my_calendar_renders_month_grid_and_legend(page: Page) -> None:
    login_as(page, "Cristina Borta")
    open_calendar(page)
    expect(page.locator("#calendar-title")).to_have_text("июнь 2026")
    expect(page.locator(".calendar-grid")).to_be_visible()
    expect(page.locator(".calendar-day")).to_have_count(35)
    expect(page.locator("[aria-current='date']")).to_have_count(1)
    expect(page.locator(".calendar-legend")).to_contain_text("Праздник")
    expect(page.locator(".calendar-legend")).to_contain_text("Выходной")
    expect(page.locator(".calendar-legend")).to_contain_text("Отсутствие")
    expect(page.locator(".calendar-empty")).to_contain_text("В этом месяце отсутствий нет")


def test_holiday_cell_is_marked_with_text_and_title(page: Page) -> None:
    login_as(page, "Cristina Borta")
    open_calendar(page)
    holiday = page.locator(".calendar-day.is-holiday").first
    expect(holiday).to_be_visible()
    assert holiday.get_attribute("title") == "Праздник"


def test_today_cell_is_announced_to_assistive_tech(page: Page) -> None:
    login_as(page, "Cristina Borta")
    open_calendar(page)
    today = page.locator("[aria-current='date']")
    expect(today).to_have_class(re.compile(r"is-today"))
    assert today.inner_text().strip().startswith("15")


def test_htmx_next_month_swaps_the_grid_without_reloading(page: Page) -> None:
    login_as(page, "Cristina Borta")
    open_calendar(page)
    page.get_by_role("link", name="Следующий месяц").click()
    expect(page.locator("#calendar-title")).to_have_text("июль 2026")
    expect(page).to_have_url(re.compile(r"/me/calendar$"))
    expect(page.locator(".calendar-day")).to_have_count(35)
    page.get_by_role("link", name="Предыдущий месяц").click()
    expect(page.locator("#calendar-title")).to_have_text("июнь 2026")


def test_calendar_page_has_no_horizontal_overflow_at_mobile_width(mobile_page: Page) -> None:
    login_as(mobile_page, "Cristina Borta")
    open_calendar(mobile_page)
    assert_no_horizontal_overflow(mobile_page)
    expect(mobile_page.locator(".calendar-grid")).to_be_visible()


def test_invalid_month_is_rejected_with_422_page(page: Page) -> None:
    login_as(page, "Cristina Borta")
    response = page.goto(f"{_base_url()}/me/calendar?month=2026-13")
    assert response is not None and response.status == 422
    expect(page.locator("h1")).to_have_text("Проверьте данные")


def test_team_calendar_renders_heatmap_for_manager(page: Page) -> None:
    login_as(page, "Dmitri Ceban")
    open_team_calendar(page)
    expect(page.locator(".calendar-title")).to_have_text("июнь 2026")
    expect(page.locator(".calendar-heat").first).to_be_visible()
    expect(page.locator(".calendar-legend")).to_contain_text("Цель по присутствию")
    expect(page.locator(".calendar-legend")).to_contain_text("Число в клетке")


def test_employee_cannot_open_team_calendar(page: Page) -> None:
    login_as(page, "Cristina Borta")
    response = page.goto(f"{_base_url()}/manager/team-calendar")
    assert response is not None and response.status == 403
    expect(page.locator("h1")).to_have_text("Недостаточно прав")


def test_accountant_calendar_is_read_only_and_empty(page: Page) -> None:
    login_as(page, "Olga Bejan")
    open_calendar(page)
    expect(page.locator(".calendar-empty")).to_contain_text("В этом месяце отсутствий нет")
    expect(page.locator(".calendar-day")).to_have_count(35)


def test_owner_calendar_is_forbidden(page: Page) -> None:
    login_as(page, "Elena Popescu")
    response = page.goto(f"{_base_url()}/me/calendar")
    assert response is not None and response.status == 403
    expect(page.locator("h1")).to_have_text("Недостаточно прав")
