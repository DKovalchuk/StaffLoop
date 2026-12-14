"""AC-06 HR-disabled anchor through the delegated director UI (T14d).

The disabled-persona assertion is already covered by
``test_auth_shell.py::test_disabled_hr_persona_is_not_selectable`` and is not duplicated.
"""

from __future__ import annotations

import pytest
from playwright.sync_api import Page, expect

from tests.e2e.conftest import _base_url, goto, login_as

pytestmark = pytest.mark.e2e

ACCESS_TASK_ID = "1e000000-0000-4000-8000-000000000002"


def test_director_acts_under_delegation_and_completes_an_hr_task(page: Page) -> None:
    login_as(page, "Andrei Rusu")
    banner = page.locator(".banner--delegation")
    expect(banner).to_be_visible()
    expect(banner).to_contain_text("Вы действуете по делегированию полномочий")

    goto(page, "/hr/offboarding")
    expect(page.locator("#offboarding-board")).to_be_visible()
    row = page.locator('tr[data-testid^="offboarding-row-"]').filter(has_text="Natalia Cojocaru")
    expect(row).to_have_count(1)
    row.get_by_role("link", name="Открыть").click()
    expect(page.locator("#offboarding-case")).to_be_visible()

    task = page.locator(f'[data-testid="task-{ACCESS_TASK_ID}"]')
    expect(task).to_be_visible()
    task.locator('select[name="evidence_kind"]').select_option("note")
    task.locator('textarea[name="evidence_note"]').fill(
        "Access revoked by the director while HR is disabled"
    )
    task.get_by_role("button", name="Завершить задачу").click()

    expect(page.locator(".toast")).to_contain_text("Задача выполнена.")
    expect(page.locator(f'[data-testid="task-{ACCESS_TASK_ID}"]')).to_contain_text("Выполнено")
    expect(page.locator("#offboarding-case")).to_contain_text("Чек-лист")


def test_employee_cannot_open_the_hr_offboarding_board(page: Page) -> None:
    login_as(page, "Tatiana Lupu")
    nav = page.get_by_role("navigation", name="Основная навигация")
    expect(nav.get_by_role("link", name="Увольнение")).to_have_count(0)
    response = page.goto(f"{_base_url()}/hr/offboarding")
    assert response is not None and response.status == 403
    expect(page.locator("h1")).to_have_text("Недостаточно прав")
