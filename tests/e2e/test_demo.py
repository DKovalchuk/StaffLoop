"""P16 demo panel, automation/human ledger and demo user controls."""

from __future__ import annotations

import re

import pytest
from playwright.sync_api import Page, expect

from tests.e2e.conftest import _base_url, create_leave, login_as, open_ledger

pytestmark = pytest.mark.e2e


def _summary(page: Page) -> str:
    return page.locator("#demo-bar summary").inner_text()


def _open_demo_bar(page: Page) -> None:
    bar = page.locator("#demo-bar")
    if bar.get_attribute("open") is None:
        bar.locator("summary").click()


def _set_demo_date(page: Page, value: str) -> None:
    _open_demo_bar(page)
    page.locator("#demo-now").fill(value)
    page.get_by_role("button", name="Установить дату").click()
    expect(page).to_have_url(re.compile(r"/demo/ledger"))
    expect(page.locator("#demo-bar")).to_be_visible()


def _ledger_row(page: Page, name: str):
    return page.locator("tbody tr").filter(has_text=name).first


def test_demo_panel_is_visible_for_operator_only(page: Page) -> None:
    login_as(page, "Andrei Rusu")
    expect(page.locator("#demo-bar")).to_be_visible()
    expect(page.locator("#demo-bar")).to_contain_text("Демо ·")
    expect(page.locator("#demo-bar")).to_contain_text("авто")
    expect(page.locator("#demo-bar")).to_contain_text("люди")
    login_as(page, "Cristina Borta")
    expect(page.locator("#demo-bar")).to_have_count(0)


def test_demo_clock_advance_and_absolute_date_restore(page: Page) -> None:
    login_as(page, "Andrei Rusu")
    _set_demo_date(page, "2026-06-15T09:00")
    assert "15.06.2026" in _summary(page)
    _open_demo_bar(page)
    page.get_by_role("button", name="+1 дн.").click()
    expect(page).to_have_url(re.compile(r"/demo/ledger"))
    expect(page.locator("#demo-bar")).to_contain_text("16.06.2026")
    _set_demo_date(page, "2026-06-15T09:00")
    expect(page.locator("#demo-bar")).to_contain_text("15.06.2026")


def test_demo_run_due_jobs_and_ledger_counters(page: Page) -> None:
    login_as(page, "Andrei Rusu")
    open_ledger(page)
    expect(page.locator(".sla-strip")).to_contain_text("Решения автоматики")
    expect(page.locator(".sla-strip")).to_contain_text("Решения людей")
    expect(page.locator(".sla-strip")).to_contain_text("Оценка, не измерение")
    _open_demo_bar(page)
    page.get_by_role("button", name="Выполнить задачи").click()
    expect(page).to_have_url(re.compile(r"/demo/ledger\?flash=demo_clock"))
    expect(page.locator(".toast")).to_contain_text("Виртуальное время обновлено")


def test_demo_ledger_shows_entries_and_controls(page: Page) -> None:
    login_as(page, "Andrei Rusu")
    open_ledger(page)
    expect(page.locator("#ledger-title")).to_be_visible()
    expect(page.locator("section[aria-labelledby='ledger-title'] table")).to_have_count(1)
    expect(page.locator("section[aria-labelledby='demo-users-title'] table")).to_have_count(1)
    expect(page.get_by_role("heading", name="Демо-пользователи")).to_be_visible()
    expect(page.get_by_role("heading", name="Сброс демо")).to_be_visible()
    expect(page.locator("#seed-profile")).to_be_visible()
    expect(page.locator("#reset-reason")).to_be_visible()


def test_employee_cannot_open_demo_ledger(page: Page) -> None:
    login_as(page, "Cristina Borta")
    response = page.goto(f"{_base_url()}/demo/ledger")
    assert response is not None and response.status == 403
    expect(page.locator("h1")).to_have_text("Недостаточно прав")


def test_demo_toggle_user_disables_and_reenables(page: Page) -> None:
    login_as(page, "Andrei Rusu")
    open_ledger(page)
    row = _ledger_row(page, "Tatiana Lupu")
    expect(row).to_contain_text("Активен")
    row.locator("input[name=reason]").fill("e2e toggle rehearsal")
    row.get_by_role("button", name="Переключить").click()
    expect(page).to_have_url(re.compile(r"/demo/ledger"))
    expect(_ledger_row(page, "Tatiana Lupu")).to_contain_text("Отключён")
    page.context.clear_cookies()
    page.goto(f"{_base_url()}/auth/login")
    expect(page.get_by_role("button", name=re.compile("^Tatiana Lupu"))).to_be_disabled()
    login_as(page, "Andrei Rusu")
    open_ledger(page)
    row = _ledger_row(page, "Tatiana Lupu")
    row.locator("input[name=reason]").fill("e2e toggle restore")
    row.get_by_role("button", name="Переключить").click()
    expect(page.locator("#demo-bar")).to_be_visible()
    login_as(page, "Tatiana Lupu")
    expect(page.locator("h1")).to_have_text(re.compile("Tatiana, .+"))


def test_demo_persona_roster_shows_all_roles(page: Page) -> None:
    login_as(page, "Andrei Rusu")
    open_ledger(page)
    table = page.locator("table").last
    expect(table).to_contain_text("Директор")
    expect(table).to_contain_text("Бухгалтер")
    expect(table).to_contain_text("HR-специалист")
    expect(table).to_contain_text("Собственник")
    expect(table).to_contain_text("salariat" if False else "Сотрудник")


def test_demo_ledger_shows_audit_entries_after_a_decision(page: Page) -> None:
    login_as(page, "Andrei Rusu")
    create_leave(page, start="2026-12-01", end="2026-12-03")
    open_ledger(page)
    entries = page.locator("section[aria-labelledby='ledger-title']")
    expect(entries).to_be_visible()
    expect(entries.locator("tbody tr").first).to_be_visible()
    expect(entries).to_contain_text("Человек")


def test_demo_ledger_has_no_horizontal_overflow(page: Page) -> None:
    login_as(page, "Andrei Rusu")
    open_ledger(page)
    width = page.evaluate(
        "() => ({scroll: document.documentElement.scrollWidth, client: document.documentElement.clientWidth})"
    )
    assert width["scroll"] <= width["client"] + 1, width
