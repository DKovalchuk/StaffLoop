"""P15 decision-trace viewer: facts, rules, effects, replay and raw JSON."""

from __future__ import annotations

import re

import pytest
from playwright.sync_api import Page, expect

from tests.e2e.conftest import _base_url, create_leave, login_as

pytestmark = pytest.mark.e2e


def _create_traceable_request(page: Page) -> tuple[str, str]:
    login_as(page, "Cristina Borta")
    request_id = create_leave(page, start="2026-11-23", end="2026-11-25")
    number = page.locator("#request-result code").first.inner_text().strip()
    page.get_by_role("link", name="Открыть обоснование").click()
    expect(page).to_have_url(re.compile(rf"/requests/{re.escape(request_id)}/trace"))
    return request_id, number


def test_trace_viewer_renders_all_sections(page: Page) -> None:
    _, number = _create_traceable_request(page)
    expect(page.locator("h1")).to_contain_text(number)
    expect(page.locator("#trace-outcome")).to_be_visible()
    expect(page.locator("#trace-facts")).to_be_visible()
    expect(page.locator("#trace-rules")).to_be_visible()
    expect(page.locator("#trace-effects")).to_be_visible()
    assert page.locator("h1").count() == 1


def test_trace_facts_table_contains_policy_snapshot(page: Page) -> None:
    _create_traceable_request(page)
    rows = page.locator("#trace-facts tbody tr")
    assert rows.count() >= 10
    expect(page.locator("#trace-facts")).to_contain_text("annual.entitlement_days")
    expect(page.locator("#trace-facts")).to_contain_text("balance.remaining_amount")
    expect(page.locator("#trace-facts")).to_contain_text("машинные ключи")


def test_trace_rules_or_guard_explanation_is_rendered(page: Page) -> None:
    _create_traceable_request(page)
    rules = page.locator("#trace-rules")
    expect(rules).to_be_visible()
    if page.locator(".rule-row").count() == 0:
        expect(rules).to_contain_text("Правила не оценивались")
    else:
        expect(page.locator(".rule-row").first).to_contain_text("приоритет")


def test_trace_effects_show_balance_and_veto(page: Page) -> None:
    _create_traceable_request(page)
    effects = page.locator("#trace-effects")
    expect(effects).to_contain_text("Остаток отпуска")
    expect(effects).to_contain_text("Окно вето")
    expect(effects).to_contain_text("Требуемая роль")


def test_trace_raw_json_can_be_expanded(page: Page) -> None:
    _create_traceable_request(page)
    details = page.locator("details.raw-card")
    expect(details).to_be_visible()
    details.locator("summary").click()
    pre = details.locator("pre code")
    expect(pre).to_be_visible()
    text = pre.inner_text()
    assert '"facts_snapshot"' in text
    assert '"policy_version"' in text
    assert '"trace_id"' in text


def test_trace_of_a_foreign_request_is_not_found(page: Page) -> None:
    login_as(page, "Pavel Moraru")
    request_id = create_leave(page, start="2026-12-14", end="2026-12-16")
    login_as(page, "Cristina Borta")
    response = page.goto(f"{_base_url()}/requests/{request_id}/trace")
    assert response is not None and response.status == 404
    expect(page.locator("h1")).to_have_text("Не найдено")
    expect(page.get_by_text("REQ-2026-")).to_have_count(0)


def test_trace_link_is_hidden_for_a_request_without_a_trace(page: Page) -> None:
    login_as(page, "Cristina Borta")
    page.goto(f"{_base_url()}/me/requests")
    # The seeded pending request has no DecisionTrace; no dead trace link is rendered.
    row = page.locator("#requests-list tr").filter(has_text="REQ-2026-0005")
    expect(row).to_be_visible()
    assert row.locator("a[href*='/trace']").count() == 0
