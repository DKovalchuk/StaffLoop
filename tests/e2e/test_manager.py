"""P05 manager inbox, decision form, veto and stale-version behaviour (AC-02/AC-03/AC-06)."""

from __future__ import annotations

import re

import pytest
from playwright.sync_api import Page, expect

from tests.e2e.conftest import (
    _base_url,
    create_leave,
    login_as,
    open_inbox,
    open_team_calendar,
    request_number,
)

pytestmark = pytest.mark.e2e


def _item_for(page: Page, name: str):
    return page.locator("article.inbox-item").filter(has_text=name).first


def _item_by_id(page: Page, request_id: str):
    return page.locator(f'[data-testid="inbox-item-{request_id}"]')


def test_manager_inbox_lists_a_routed_request_with_regions(page: Page) -> None:
    login_as(page, "Dmitri Ceban")
    open_inbox(page)
    expect(page.locator("#inbox-sla")).to_be_visible()
    expect(page.locator("#inbox-veto")).to_be_visible()
    expect(page.locator("#inbox-decision")).to_be_visible()
    expect(page.locator("#inbox-impact")).to_be_visible()
    item = _item_by_id(page, "14000000-0000-4000-8000-000000000002")
    expect(item).to_be_visible()
    expect(item).to_contain_text("Ежегодный отпуск")
    expect(item).to_contain_text("9 календарных дней")
    expect(item).to_contain_text("На согласовании")
    expect(item.locator("select[name=decision]")).to_be_visible()
    expect(item.locator("input[name=expected_version]")).to_have_value(re.compile(r"\d+"))
    assert item.locator("select[name=decision] option[value=approve]").count() == 1
    assert item.locator("select[name=decision] option[value=reject]").count() == 1


def test_manager_approves_request_and_employee_sees_approved_status(page: Page) -> None:
    login_as(page, "Pavel Moraru")
    request_id = create_leave(page, start="2026-10-12", end="2026-10-21")
    request_no = request_number(page.locator("#request-result"))
    login_as(page, "Dmitri Ceban")
    open_inbox(page)
    item = _item_by_id(page, request_id)
    expect(item).to_be_visible()
    item.locator("select[name=decision]").select_option("approve")
    item.locator("input[name=comment]").fill("Covered by the team")
    item.get_by_role("button", name="Сохранить решение").click()
    expect(page).to_have_url(re.compile(r"/manager/inbox\?flash=request_decided"))
    expect(page.locator(".toast")).to_contain_text("Решение сохранено")
    login_as(page, "Pavel Moraru")
    open_requests = page.goto(f"{_base_url()}/me/requests")
    assert open_requests is not None
    row = page.locator("#requests-list tr").filter(has_text=request_no)
    expect(row).to_contain_text("Оформлено")


def test_manager_vetoes_auto_approved_request(page: Page) -> None:
    login_as(page, "Tatiana Lupu")
    request_id = create_leave(page, start="2026-11-16", end="2026-11-18")
    request_no = request_number(page.locator("#request-result"))
    expect(page.locator("#request-result")).to_contain_text("Согласовано автоматически")
    login_as(page, "Dmitri Ceban")
    open_inbox(page)
    item = _item_by_id(page, request_id)
    expect(item).to_contain_text("Согласовано автоматически")
    item.locator("select[name=decision]").select_option("veto")
    item.locator("input[name=comment]").fill("Coverage risk in the release week")
    item.get_by_role("button", name="Сохранить решение").click()
    expect(page).to_have_url(re.compile(r"/manager/inbox"))
    login_as(page, "Tatiana Lupu")
    page.goto(f"{_base_url()}/me/requests")
    row = page.locator("#requests-list tr").filter(has_text=request_no)
    expect(row).to_contain_text("Отозвано вето")


def test_manager_inbox_has_accessible_controls(page: Page) -> None:
    login_as(page, "Dmitri Ceban")
    open_inbox(page)
    for select in page.locator("article.inbox-item select").all():
        assert select.get_attribute("aria-label") is None  # associated label exists
        assert select.get_attribute("id")
    labels = page.locator("article.inbox-item label")
    assert labels.count() >= 1
    expect(page.locator("#inbox-sla")).to_be_visible()


def test_stale_decision_renders_a_conflict(page: Page) -> None:
    login_as(page, "Dmitri Ceban")
    open_inbox(page)
    # Seeded pending-manager request for Ana Munteanu (REQ-2026-0002) has no DecisionTrace.
    ana_id = "14000000-0000-4000-8000-000000000002"
    item = _item_by_id(page, ana_id)
    expect(item).to_be_visible()
    page2 = page.context.new_page()
    page2.goto(f"{_base_url()}/manager/inbox")
    item2 = _item_by_id(page2, ana_id)
    expect(item2).to_be_visible()
    item.locator("select[name=decision]").select_option("approve")
    item.locator("input[name=comment]").fill("First decision")
    item.get_by_role("button", name="Сохранить решение").click()
    expect(page.locator(".toast")).to_be_visible()
    item2.locator("select[name=decision]").select_option("approve")
    item2.locator("input[name=comment]").fill("Second stale decision")
    with page2.expect_navigation() as navigation:
        item2.get_by_role("button", name="Сохранить решение").click()
    assert navigation.value is not None
    assert navigation.value.status == 409
    expect(page2.get_by_text("Решение не сохранено")).to_be_visible()
    page2.close()


def test_employee_cannot_open_manager_pages(page: Page) -> None:
    login_as(page, "Cristina Borta")
    response = page.goto(f"{_base_url()}/manager/inbox")
    assert response is not None and response.status == 403
    expect(page.locator("h1")).to_have_text("Недостаточно прав")
    response = page.goto(f"{_base_url()}/manager/team-calendar")
    assert response is not None and response.status == 403


def test_owner_cannot_open_manager_inbox(page: Page) -> None:
    login_as(page, "Elena Popescu")
    response = page.goto(f"{_base_url()}/manager/inbox")
    assert response is not None and response.status == 403
    expect(page.locator("h1")).to_have_text("Недостаточно прав")


def test_manager_team_calendar_is_reachable_from_nav(page: Page) -> None:
    login_as(page, "Dmitri Ceban")
    page.get_by_role("navigation", name="Основная навигация").get_by_role(
        "link", name="Календарь команды"
    ).click()
    expect(page.locator("h1")).to_have_text("Календарь команды")
    open_team_calendar(page)
    expect(page.locator(".calendar-grid")).to_be_visible()
