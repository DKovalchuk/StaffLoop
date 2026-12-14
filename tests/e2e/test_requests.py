"""P03 request list, leave form, sick form and server verdicts (AC-02/AC-04/AC-16)."""

from __future__ import annotations

import re

import pytest
from playwright.sync_api import Page, expect

from tests.e2e.conftest import (
    _base_url,
    create_leave,
    create_sick,
    login_as,
    open_requests,
    request_number,
)

pytestmark = pytest.mark.e2e


def test_requests_page_separates_history_and_creation(page: Page) -> None:
    login_as(page, "Cristina Borta")
    open_requests(page)
    expect(page.locator("h1")).to_have_text("Мои заявки")
    expect(page.locator("#requests-list")).to_be_visible()
    expect(page.locator("#new")).to_have_count(0)
    expect(page.locator("#sick")).to_have_count(0)
    page.get_by_role("link", name="Новая заявка").click()
    expect(page).to_have_url(re.compile(r"/me/requests\?view=leave"))
    expect(page.locator("#new")).to_be_visible()
    expect(page.locator("#requests-list")).to_have_count(0)
    expect(page.locator("#leave-reason")).to_have_attribute("maxlength", "500")
    expect(page.get_by_label("Тип отсутствия")).to_be_visible()
    page.get_by_role("link", name="Сообщить о больничном").click()
    expect(page).to_have_url(re.compile(r"/me/requests\?view=sick"))
    expect(page.locator("#sick")).to_be_visible()
    expect(page.locator("#sick input[name='_csrf']")).to_have_count(1)
    expect(page.locator("#sick input[name='_idempotency_key']")).to_have_count(1)


def test_annual_leave_auto_approval_renders_result_and_list(page: Page) -> None:
    login_as(page, "Tatiana Lupu")
    request_id = create_leave(page, start="2026-11-09", end="2026-11-11")
    result = page.locator("#request-result")
    expect(result).to_contain_text("Результат заявки")
    expect(result.get_by_text("Согласовано автоматически")).to_be_visible()
    number = request_number(result)
    assert number.startswith("REQ-2026-")
    expect(page.locator("#requests-list")).to_contain_text(number)
    expect(page.locator("#requests-list")).to_contain_text("9–11 ноября 2026")
    expect(page.locator("#requests-list")).to_contain_text("3 календарных дня")
    expect(result.get_by_role("link", name="Открыть обоснование")).to_have_attribute(
        "href", f"/requests/{request_id}/trace"
    )


def test_leave_validation_error_stays_in_the_leave_form(page: Page) -> None:
    login_as(page, "Cristina Borta")
    open_requests(page, view="leave")
    page.locator("#start-date").fill("2026-08-13")
    page.locator("#end-date").fill("2026-08-12")
    page.get_by_role("button", name="Проверить и отправить").click()
    expect(page.locator("#requests-form-errors")).to_be_visible()
    expect(page.locator("#requests-form-errors")).to_contain_text(
        "Дата окончания раньше даты начала"
    )
    expect(page.locator("#start-date")).to_have_attribute("aria-invalid", "true")
    expect(page.locator("#sick-form-errors")).to_have_count(0)
    expect(page.locator("h1")).to_have_text("Мои заявки")


def test_sick_report_shows_pay_split_and_recorded_status(page: Page) -> None:
    login_as(page, "Cristina Borta")
    create_sick(page, start="2026-06-22", end="2026-06-24")
    result = page.locator("#request-result")
    expect(result.get_by_text("Зафиксировано")).to_be_visible()
    expect(result).to_contain_text("Распределение оплаты")
    expect(result).to_contain_text("Работодатель, дней")
    expect(result).to_contain_text("3")
    expect(result).to_contain_text("CNAS, дней")
    expect(result).to_contain_text("0")


def test_sick_validation_error_stays_in_the_sick_form(page: Page) -> None:
    login_as(page, "Cristina Borta")
    open_requests(page, view="sick")
    page.locator("#sick-start").fill("2026-06-25")
    page.locator("#sick-end").fill("2026-06-24")
    page.locator("#cert-number").fill("MC-INVALID")
    page.locator("#cert-issued").fill("2026-06-24")
    page.get_by_role("button", name="Зафиксировать больничный").click()
    expect(page.locator("#sick-form-errors")).to_be_visible()
    expect(page.locator("#sick-form-errors")).to_contain_text("Проверьте заявку")
    expect(page.locator("#sick-start")).to_have_attribute("aria-invalid", "true")
    expect(page.locator("#requests-form-errors")).to_have_count(0)


def test_status_filter_narrows_the_request_table(page: Page) -> None:
    login_as(page, "Cristina Borta")
    request_id = create_leave(page, start="2026-12-07", end="2026-12-09")
    del request_id
    number = request_number(page.locator("#request-result"))
    open_requests(page)
    page.locator("#filter-status").select_option("rejected")
    page.locator(".requests-toolbar").get_by_role("button", name="Применить").click()
    expect(page.locator("#requests-list")).to_contain_text(number)
    page.locator("#filter-status").select_option("auto_approved")
    page.locator(".requests-toolbar").get_by_role("button", name="Применить").click()
    expect(page.locator("#requests-list")).not_to_contain_text(number)
    expect(page.locator("#requests-list")).to_contain_text("Заявок пока нет")


def test_no_javascript_leave_form_falls_back_to_full_page(no_js_page: Page) -> None:
    page = no_js_page
    login_as(page, "Cristina Borta")
    open_requests(page, view="leave")
    page.locator("#absence-type").select_option("annual")
    page.locator("#start-date").fill("2026-08-17")
    page.locator("#end-date").fill("2026-08-19")
    page.get_by_role("button", name="Проверить и отправить").click()
    expect(page).to_have_url(re.compile(r"/me/requests\?created="))
    expect(page.locator("#request-result")).to_be_visible()


def test_missing_csrf_token_is_rejected(page: Page) -> None:
    login_as(page, "Cristina Borta")
    open_requests(page, view="leave")
    page.locator("#start-date").fill("2026-08-24")
    page.locator("#end-date").fill("2026-08-26")
    page.locator("#new input[name='_csrf']").evaluate("el => el.remove()")
    page.locator("#new form[method='post']").evaluate(
        "form => { form.removeAttribute('hx-post'); form.submit(); }"
    )
    expect(page.locator("h1")).to_have_text("Недостаточно прав")
    expect(page.get_by_text("Форма устарела")).to_be_visible()


def test_accountant_requests_page_explains_self_service_gap(page: Page) -> None:
    login_as(page, "Olga Bejan")
    open_requests(page)
    expect(page.get_by_text("нет доступа к личным заявкам")).to_be_visible()
    expect(page.locator("#requests-list")).to_be_visible()
    expect(page.locator("#new")).to_have_count(0)
    expect(page.locator("#sick")).to_have_count(0)


def test_owner_requests_page_is_forbidden(page: Page) -> None:
    login_as(page, "Elena Popescu")
    response = page.goto(f"{_base_url()}/me/requests")
    assert response is not None and response.status == 403
    expect(page.locator("h1")).to_have_text("Недостаточно прав")
    expect(page.locator("#requests-list")).to_have_count(0)


def test_requests_page_has_accessible_labels_and_csrf(page: Page) -> None:
    login_as(page, "Cristina Borta")
    open_requests(page, view="leave")
    labels = page.locator("form[action='/me/requests'] label")
    assert labels.count() >= 5
    for index in range(labels.count()):
        label = labels.nth(index)
        assert (label.get_attribute("for") or "") != ""
    expect(page.locator("#new form[method='post']")).to_have_attribute(
        "hx-headers", re.compile("X-CSRF-Token")
    )
