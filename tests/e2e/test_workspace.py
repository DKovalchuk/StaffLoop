"""Rich workspace: overview, profile, directory, pay, growth, events and role desks."""

from __future__ import annotations

import re

import pytest
from playwright.sync_api import Page, expect

from tests.e2e.conftest import _base_url, login_as

pytestmark = pytest.mark.e2e


def test_overview_has_real_and_mock_sections(page: Page) -> None:
    login_as(page, "Cristina Borta")
    expect(page.locator("h1")).to_have_text(re.compile("Cristina, .+"))
    expect(page.locator(".banner--mock")).to_be_visible()
    expect(page.locator("#me-header")).to_be_visible()
    expect(page.locator("#balance")).to_be_visible()
    expect(page.locator("#requests-summary")).to_be_visible()
    expect(page.locator("#quick-actions")).to_be_visible()
    expect(page.locator("#upcoming")).to_be_visible()
    expect(page.locator(".event-card").first).to_be_visible()
    expect(page.locator(".person-card").first).to_be_visible()
    expect(page.locator(".goal").first).to_be_visible()
    assert page.locator("button[disabled]").count() > 0


def test_sidebar_groups_are_role_specific(page: Page) -> None:
    login_as(page, "Cristina Borta")
    nav = page.get_by_role("navigation", name="Основная навигация")
    expect(nav.get_by_role("link", name="Обзор")).to_be_visible()
    expect(nav.get_by_role("link", name="Люди")).to_be_visible()
    expect(nav.get_by_role("link", name="Расписание")).to_be_visible()
    expect(nav.get_by_role("link", name="Входящие")).to_have_count(0)
    expect(nav.get_by_role("link", name="HR-кабинет")).to_have_count(0)
    expect(nav.get_by_role("link", name="Финансы")).to_have_count(0)


def test_manager_sidebar_has_team_workspace(page: Page) -> None:
    login_as(page, "Dmitri Ceban")
    nav = page.get_by_role("navigation", name="Основная навигация")
    expect(nav.get_by_role("link", name="Команда")).to_be_visible()
    expect(nav.get_by_role("link", name="Входящие")).to_be_visible()
    expect(nav.get_by_role("link", name="Финансы")).to_have_count(0)


def test_profile_shows_contacts_comp_and_mock_actions(page: Page) -> None:
    login_as(page, "Cristina Borta")
    page.goto(f"{_base_url()}/me/profile")
    expect(page.locator("h1")).to_have_text("Мой профиль")
    expect(page.locator(".profile-hero__name")).to_have_text("Cristina Borta")
    expect(page.get_by_role("link", name="Написать")).to_have_attribute(
        "href", "mailto:cristina.borta@example.invalid"
    )
    expect(page.get_by_role("link", name="Позвонить")).to_have_attribute(
        "href", re.compile("^tel:")
    )
    expect(page.get_by_text("Cristina Borta").first).to_be_visible()
    expect(page.locator(".chip--mock").first).to_be_visible()
    expect(page.locator("button[disabled]").first).to_be_visible()
    expect(page.locator(".ws-stat__value").first).to_contain_text("19")


def test_profile_hides_salary_for_other_people(page: Page) -> None:
    login_as(page, "Cristina Borta")
    page.goto(f"{_base_url()}/directory/dmitri-ceban")
    expect(page.locator("h1")).to_have_text("Dmitri Ceban")
    expect(page.get_by_text("Показана только вилка")).to_be_visible()
    expect(page.get_by_text("Гросс в месяц")).to_have_count(0)


def test_directory_search_and_filters(page: Page) -> None:
    login_as(page, "Cristina Borta")
    page.goto(f"{_base_url()}/directory")
    expect(page.locator(".person-card")).to_have_count(13)
    page.locator("#directory-q").fill("Olga")
    page.get_by_role("button", name="Найти").click()
    expect(page.locator(".person-card")).to_have_count(1)
    expect(page.locator(".person-card")).to_contain_text("Olga Bejan")
    page.goto(f"{_base_url()}/directory")
    page.locator("#directory-unit").select_option("mock.unit.finance")
    page.get_by_role("button", name="Найти").click()
    expect(page.locator(".person-card")).to_have_count(2)


def test_directory_person_detail_has_contacts_and_manager(page: Page) -> None:
    login_as(page, "Cristina Borta")
    page.goto(f"{_base_url()}/directory/cristina-borta")
    expect(page.locator(".profile-hero__name")).to_have_text("Cristina Borta")
    expect(page.get_by_text("HR operations")).to_be_visible()
    expect(page.get_by_text("@cristina_borta")).to_be_visible()
    expect(page.get_by_role("link", name="Andrei Rusu").first).to_be_visible()
    expect(page.get_by_text("Документы", exact=True)).to_have_count(0)


def test_payroll_page_has_payslips_and_disabled_download(page: Page) -> None:
    login_as(page, "Cristina Borta")
    page.goto(f"{_base_url()}/me/payroll")
    expect(page.locator("h1")).to_have_text("Мои выплаты")
    expect(page.locator(".ws-stat__value").first).to_contain_text("19")
    expect(page.locator("table tbody tr")).to_have_count(3)
    expect(page.get_by_text("Демонстрационные суммы", exact=False)).to_be_visible()
    expect(page.locator("button[disabled]").first).to_be_visible()


def test_growth_page_has_goals_and_reviews(page: Page) -> None:
    login_as(page, "Cristina Borta")
    page.goto(f"{_base_url()}/me/growth")
    expect(page.locator("h1")).to_have_text("План развития")
    expect(page.locator(".goal").first).to_be_visible()
    expect(page.locator("progress.meter")).to_have_count(6)
    expect(page.get_by_text("2025 H2")).to_be_visible()
    expect(page.locator(".course").first).to_be_visible()


def test_schedule_page_has_week_and_one_on_one(page: Page) -> None:
    login_as(page, "Cristina Borta")
    page.goto(f"{_base_url()}/me/schedule")
    expect(page.locator("h1")).to_have_text("Моё расписание")
    expect(page.locator(".week-list li")).to_have_count(5)
    expect(page.get_by_text("1:1 с", exact=False)).to_be_visible()
    expect(page.locator(".event-card").first).to_be_visible()


def test_company_events_page_filters_and_announcements(page: Page) -> None:
    login_as(page, "Cristina Borta")
    page.goto(f"{_base_url()}/company/events")
    expect(page.locator("h1")).to_have_text("События компании")
    expect(page.locator(".event-card")).to_have_count(5)
    page.locator(".chip-row").get_by_role("link", name="Люди").click()
    expect(page.locator(".event-card")).to_have_count(1)
    expect(page.get_by_text("Wellbeing: прогулка и кофе")).to_be_visible()
    expect(page.get_by_role("heading", name="Объявления")).to_be_visible()
    expect(page.get_by_role("heading", name="Дни рождения")).to_be_visible()


def test_manager_team_page_has_roster_and_pending_link(page: Page) -> None:
    login_as(page, "Dmitri Ceban")
    page.goto(f"{_base_url()}/manager/team")
    expect(page.locator("h1")).to_have_text("Моя команда")
    expect(page.locator(".person-card")).to_have_count(6)
    expect(page.get_by_role("link", name="Открыть входящие")).to_have_attribute(
        "href", "/manager/inbox"
    )
    expect(page.locator("button[disabled]").first).to_be_visible()


def test_employee_cannot_open_manager_hr_or_finance_desks(page: Page) -> None:
    login_as(page, "Cristina Borta")
    for path in ("/manager/team", "/hr/workspace", "/finance/overview", "/company/overview"):
        response = page.goto(f"{_base_url()}{path}")
        assert response is not None and response.status == 403, path


def test_director_opens_hr_finance_and_company_desks(page: Page) -> None:
    login_as(page, "Andrei Rusu")
    for path, heading in (
        ("/hr/workspace", "HR-кабинет"),
        ("/finance/overview", "Финансовый обзор"),
        ("/company/overview", "Обзор компании"),
    ):
        response = page.goto(f"{_base_url()}{path}")
        assert response is not None and response.status == 200, path
        expect(page.locator("h1")).to_have_text(heading)


def test_accountant_opens_finance_but_not_hr(page: Page) -> None:
    login_as(page, "Olga Bejan")
    response = page.goto(f"{_base_url()}/finance/overview")
    assert response is not None and response.status == 200
    expect(page.locator("h1")).to_have_text("Финансовый обзор")
    response = page.goto(f"{_base_url()}/hr/workspace")
    assert response is not None and response.status == 403


def test_owner_opens_company_overview_but_not_payroll(page: Page) -> None:
    login_as(page, "Elena Popescu")
    response = page.goto(f"{_base_url()}/company/overview")
    assert response is not None and response.status == 200
    expect(page.locator("h1")).to_have_text("Обзор компании")
    response = page.goto(f"{_base_url()}/me/payroll")
    assert response is not None and response.status == 403


def test_workspace_pages_have_no_inline_scripts_or_styles(page: Page) -> None:
    login_as(page, "Cristina Borta")
    for path in (
        "/me",
        "/me/profile",
        "/directory",
        "/me/payroll",
        "/me/growth",
        "/company/events",
    ):
        page.goto(f"{_base_url()}{path}")
        count = page.evaluate(
            "() => document.querySelectorAll('main [style], main script:not([src])').length"
        )
        assert count == 0, path


def test_sidebar_role_specific_entries_for_director_accountant_owner(page: Page) -> None:
    login_as(page, "Andrei Rusu")
    nav = page.get_by_role("navigation", name="Основная навигация")
    for label in ("Команда", "HR-кабинет", "Финансы", "Компания", "Журнал демо"):
        expect(nav.get_by_role("link", name=label)).to_be_visible()
    login_as(page, "Olga Bejan")
    nav = page.get_by_role("navigation", name="Основная навигация")
    expect(nav.get_by_role("link", name="Финансы")).to_be_visible()
    expect(nav.get_by_role("link", name="HR-кабинет")).to_have_count(0)
    expect(nav.get_by_role("link", name="Команда")).to_have_count(0)
    login_as(page, "Elena Popescu")
    nav = page.get_by_role("navigation", name="Основная навигация")
    expect(nav.get_by_role("link", name="Компания")).to_be_visible()
    expect(nav.get_by_role("link", name="Выплаты")).to_have_count(0)
    expect(nav.get_by_role("link", name="Мои заявки")).to_have_count(0)
