"""AC-05 P03/P09: resignation form, director board, scoped manager tasks (T14d)."""

from __future__ import annotations

import re

import pytest
from playwright.sync_api import Page, expect

from tests.e2e.conftest import _base_url, goto, login_as, open_ledger

pytestmark = pytest.mark.e2e

HANDOVER_TASK_ID = "1e000000-0000-4000-8000-000000000001"
ACCESS_TASK_ID = "1e000000-0000-4000-8000-000000000002"
EXIT_TASK_ID = "1e000000-0000-4000-8000-000000000003"
PAYROLL_TASK_ID = "1e000000-0000-4000-8000-000000000004"
ASSET_TASK_ID = "1e000000-0000-4000-8000-000000000005"


def _task(page: Page, task_id: str):
    return page.locator(f'[data-testid="task-{task_id}"]')


@pytest.fixture
def restored_seed(page: Page):
    """P03 creates a real case; reseed so later e2e tests start from the demo fixture."""
    yield
    login_as(page, "Andrei Rusu")
    open_ledger(page)
    page.locator("#reset-reason").fill("e2e offboarding cleanup")
    page.get_by_role("button", name="Сбросить и пересоздать").click()
    expect(page).to_have_url(re.compile(r"/auth/login\?flash=demo_reset"))


def _complete_task(page: Page, task_id: str, note: str) -> None:
    task = _task(page, task_id)
    expect(task).to_be_visible()
    disclosure = task.locator("details.task-disclosure")
    if disclosure.count() and disclosure.get_attribute("open") is None:
        disclosure.locator("summary").click()
    task.locator('select[name="evidence_kind"]').select_option("note")
    task.locator('textarea[name="evidence_note"]').fill(note)
    task.get_by_role("button", name="Завершить задачу").click()
    expect(page.locator(".toast")).to_contain_text("Задача выполнена.")
    expect(_task(page, task_id)).to_contain_text("Выполнено")


def test_director_sees_the_full_board_and_completes_his_task(page: Page) -> None:
    login_as(page, "Andrei Rusu")
    goto(page, "/hr/offboarding")
    expect(page.locator("h1")).to_have_text("Увольнение")
    row = page.locator('tr[data-testid^="offboarding-row-"]').filter(has_text="Natalia Cojocaru")
    expect(row).to_have_count(1)
    row.get_by_role("link", name="Открыть").click()
    expect(page.locator("#offboarding-case")).to_be_visible()
    expect(page.locator("#offboarding-case")).to_contain_text("Чек-лист")

    progress_before = page.locator("#checklist-title .muted").inner_text()
    _complete_task(page, EXIT_TASK_ID, "Exit interview completed in the e2e run")
    progress_after = page.locator("#checklist-title .muted").inner_text()
    assert int(progress_after.split("/")[0]) == int(progress_before.split("/")[0]) + 1

    # The manager/accountant/admin tasks are not the director's to complete.
    for task_id in (HANDOVER_TASK_ID, PAYROLL_TASK_ID, ASSET_TASK_ID):
        expect(_task(page, task_id).locator("form")).to_have_count(0)
    # A completed task form is not offered again.
    expect(_task(page, EXIT_TASK_ID).locator("form")).to_have_count(0)


def test_manager_sees_only_his_scoped_case_without_compensation(page: Page) -> None:
    login_as(page, "Dmitri Ceban")
    goto(page, "/hr/offboarding")
    expect(page.locator("#offboarding-my-tasks")).to_be_visible()
    expect(page.locator("#offboarding-list")).to_have_count(0)
    expect(page.locator("#offboarding-case")).to_have_count(0)
    expect(page.get_by_text("Компенсация")).to_have_count(0)
    my_case = page.locator('[data-testid^="my-case-"]').filter(has_text="Natalia Cojocaru")
    expect(my_case).to_have_count(1)
    expect(_task(page, HANDOVER_TASK_ID)).to_contain_text("В работе")

    _complete_task(page, HANDOVER_TASK_ID, "Handover notes delivered to the senior specialist")
    expect(page.get_by_text("Компенсация")).to_have_count(0)


def test_employee_cannot_open_the_offboarding_board(page: Page) -> None:
    login_as(page, "Tatiana Lupu")
    response = page.goto(f"{_base_url()}/hr/offboarding")
    assert response is not None and response.status == 403
    expect(page.locator("h1")).to_have_text("Недостаточно прав")


def test_employee_resignation_form_creates_a_visible_case(page: Page, restored_seed: None) -> None:
    login_as(page, "Cristina Borta")
    goto(page, "/me/requests?view=resignation")
    form = page.locator('[data-testid="resignation-form"]')
    expect(form).to_be_visible()
    expect(page.get_by_role("heading", name="Подать заявление об увольнении")).to_be_visible()

    page.locator("#resignation-date").fill("2026-06-15")
    page.locator("#resignation-ground").select_option("standard")
    page.locator("#resignation-reason").fill("Relocation to another city")
    page.locator("#resignation-handover").fill("Handover notes are in the shared folder")
    form.get_by_role("button", name="Подать заявление").click()

    expect(page).to_have_url(re.compile(r"/me/requests\?resignation=[0-9a-f-]+"))
    result = page.locator('[data-testid="resignation-result"]')
    expect(result).to_be_visible()
    expect(result).to_contain_text("Заявление принято")
    expect(result).to_contain_text("Дней notice")
    expect(result).to_contain_text("14")
    expect(result).to_contain_text("Последний рабочий день")
    expect(result).to_contain_text("Дни компенсации")
    expect(result.get_by_role("button", name=re.compile("Отозвать"))).to_have_count(0)
    expect(result.get_by_role("link", name=re.compile("Отозвать"))).to_have_count(0)

    login_as(page, "Andrei Rusu")
    goto(page, "/hr/offboarding")
    board = page.locator("#offboarding-list")
    expect(
        board.locator('tr[data-testid^="offboarding-row-"]').filter(has_text="Cristina Borta")
    ).to_have_count(1)
