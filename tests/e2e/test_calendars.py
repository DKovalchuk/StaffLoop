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
    expect(page.locator(".calendar-legend")).to_contain_text("Ежегодный отпуск")
    expect(page.locator(".calendar-empty")).to_contain_text("В этом месяце отсутствий нет")


def test_holiday_cell_is_marked_with_text_and_title(page: Page) -> None:
    login_as(page, "Cristina Borta")
    open_calendar(page)
    holiday = page.locator(".calendar-day.is-holiday").first
    expect(holiday).to_be_visible()
    assert "Международный день защиты детей" in (holiday.get_attribute("title") or "")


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


def test_calendar_shows_reason_labels_and_full_holiday_name(page: Page) -> None:
    login_as(page, "Sergiu Rotaru")
    open_calendar(page)
    holiday = page.locator(".calendar-event--holiday").first
    expect(holiday).to_have_text("Международный день защиты детей")
    expect(holiday).to_have_attribute("title", "Международный день защиты детей")
    labels = page.locator(".calendar-event--sick")
    expect(labels).to_have_count(5)
    expect(labels.first).to_have_text("Больничный")
    expect(page.locator(".calendar-event--weekend").first).to_be_visible()
    legend = page.locator(".calendar-legend")
    for label in ("Праздник", "Выходной", "Ежегодный отпуск", "Больничный", "Без оплаты", "Отгул"):
        expect(legend).to_contain_text(label)


def test_calendar_day_panel_opens_with_the_reason(page: Page) -> None:
    login_as(page, "Sergiu Rotaru")
    open_calendar(page)
    href = page.locator("[aria-current='date'] .calendar-day__hit").get_attribute("href")
    assert href is not None and "day=2026-06-15" in href
    page.locator("[aria-current='date'] .calendar-day__hit").click()
    expect(page).to_have_url(re.compile(r"/me/calendar$"))
    panel = page.locator("#calendar-day-panel")
    expect(panel).to_contain_text("15 июня 2026")
    expect(panel).to_contain_text("Больничный")
    expect(panel).to_contain_text("Создать заявку")


def test_calendar_no_js_day_link_opens_the_panel(page: Page) -> None:
    login_as(page, "Sergiu Rotaru")
    open_calendar(page)
    href = page.locator("[aria-current='date'] .calendar-day__hit").get_attribute("href")
    assert href is not None
    response = page.goto(f"{_base_url()}/me/calendar{href}")
    assert response is not None and response.status == 200
    expect(page.locator("#calendar-day-panel")).to_contain_text("Больничный")


def test_calendar_type_colors_are_distinct(page: Page) -> None:
    login_as(page, "Sergiu Rotaru")
    open_calendar(page)
    colors = page.evaluate(
        """() => {
            const pick = (s) => {
                const el = document.querySelector(s);
                return el ? getComputedStyle(el).backgroundColor : null;
            };
            return [pick('.calendar-event--holiday'), pick('.calendar-event--sick'), pick('.calendar-event--weekend'), pick('.legend-swatch--annual'), pick('.legend-swatch--time_off')];
        }"""
    )
    assert len(set(colors)) >= 4, colors


def test_calendar_today_button_returns_to_the_current_month(page: Page) -> None:
    login_as(page, "Cristina Borta")
    open_calendar(page)
    page.get_by_role("link", name="Следующий месяц").click()
    expect(page.locator("#calendar-title")).to_have_text("июль 2026")
    page.get_by_role("link", name="Сегодня").click()
    expect(page.locator("#calendar-title")).to_have_text("июнь 2026")


def test_team_calendar_shows_holiday_and_absence_categories(page: Page) -> None:
    login_as(page, "Dmitri Ceban")
    open_team_calendar(page)
    expect(page.locator(".calendar-event--holiday").first).to_be_visible()
    expect(page.locator(".calendar-event--sick").first).to_be_visible()
    expect(page.locator(".calendar-legend")).to_contain_text("Больничный")
    expect(page.locator(".calendar-legend")).to_contain_text("Ежегодный отпуск")


def test_calendar_days_support_arrow_keyboard_navigation(page: Page) -> None:
    login_as(page, "Cristina Borta")
    open_calendar(page)
    today = page.locator("[aria-current='date'] .calendar-day__hit")
    today.focus()
    expect(today).to_be_focused()
    page.keyboard.press("ArrowRight")
    assert page.evaluate(
        "() => document.activeElement && document.activeElement.hasAttribute('data-calendar-day')"
    )
    page.keyboard.press("ArrowDown")
    assert page.evaluate(
        "() => document.activeElement && document.activeElement.hasAttribute('data-calendar-day')"
    )
    page.keyboard.press("Enter")
    expect(page.locator("#calendar-day-panel")).to_contain_text("Выбранный день")
