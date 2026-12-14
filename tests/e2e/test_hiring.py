"""S02 / AC-01: the full browser flow from scorecard to accepted offer (T14e)."""

from __future__ import annotations

import re
from urllib.parse import parse_qs, urlsplit

import pytest
from playwright.sync_api import Browser, Page, expect

from tests.e2e.conftest import _base_url, goto, login_as, open_ledger

pytestmark = pytest.mark.e2e

CANDIDATE_ID = "19000000-0000-4000-8000-000000000001"
POSITION_ID = "03000000-0000-4000-8000-000000000014"
SCHEDULE_ID = "08000000-0000-4000-8000-000000000001"
CRITERIA = (
    "dossier_accuracy",
    "client_communication",
    "tooling",
    "autonomy",
    "problem_solving",
)


@pytest.fixture
def restored_seed(page: Page):
    """The hire flow mutates the demo fixture; reseed so later e2e files stay deterministic."""
    yield
    login_as(page, "Andrei Rusu")
    open_ledger(page)
    page.locator("#reset-reason").fill("e2e hiring cleanup")
    page.get_by_role("button", name="Сбросить и пересоздать").click()
    expect(page).to_have_url(re.compile(r"/auth/login\?flash=demo_reset"))


def test_hire_flow_from_scorecard_to_accepted_offer(
    page: Page, browser: Browser, restored_seed
) -> None:
    login_as(page, "Andrei Rusu")
    goto(page, "/hr/candidates")
    expect(page.locator("h1")).to_have_text("Воронка кандидатов")
    card = page.locator(f'[data-testid="candidate-card-{CANDIDATE_ID}"]')
    expect(card).to_be_visible()
    expect(card).to_contain_text("Alexandru Ursu")
    expect(page.locator(f'[data-testid="candidate-scorecards-{CANDIDATE_ID}"]')).to_contain_text(
        "1/2 запечатано"
    )
    card.get_by_role("link", name="CV-профиль").click()
    expect(page.locator("#candidate-profile")).to_contain_text("Alexandru Ursu")
    expect(page.locator('[data-testid="interview-panel"]')).to_be_visible()
    expect(page.locator('[data-testid="interview-scorecards"]')).to_contain_text("1/2 запечатано")

    # The second, still-open blind scorecard belongs to the manager (user 4).
    login_as(page, "Dmitri Ceban")
    goto(page, f"/hr/candidates?candidate_id={CANDIDATE_ID}")
    expect(page.locator('[data-testid="candidate-scoped"]')).to_be_visible()
    expect(page.locator('[data-testid="scorecard-state-value"]')).to_contain_text("1/2")
    scorecard = page.locator('[data-testid="scorecard-form"]')
    expect(scorecard).to_be_visible()
    for criterion in CRITERIA:
        scorecard.locator(f'select[name="rating_{criterion}"]').select_option("4")
    scorecard.locator('select[name="recommendation"]').select_option("hire")
    scorecard.locator('textarea[name="summary"]').fill(
        "Strong dossier practice; ready for the offer stage."
    )
    scorecard.get_by_role("button", name="Отправить оценочный лист").click()
    expect(page).to_have_url(re.compile(rf"candidate_id={CANDIDATE_ID}&flash=scorecard_submitted"))
    expect(page.locator('[data-testid="scorecard-state-value"]')).to_contain_text("2 из 2")
    expect(page.locator('[data-testid="scorecard-state"]')).to_contain_text(
        "Оба оценочных листа отправлены."
    )
    expect(page.locator('[data-testid="scorecard-form"]')).to_have_count(0)

    login_as(page, "Andrei Rusu")
    goto(page, f"/hr/candidates/{CANDIDATE_ID}/offer")
    expect(page.get_by_test_id("form-offer-step1")).to_be_visible()
    expect(page.locator("#offer-wizard")).to_contain_text("Шаг 1 из 2")
    page.locator("#offer-position").select_option(POSITION_ID)
    page.locator("#offer-start-date").fill("2026-07-06")
    page.locator("#offer-probation").fill("3")
    page.locator("#offer-salary").fill("15000")
    page.get_by_test_id("btn-offer-next").click()
    expect(page.get_by_test_id("form-offer-step2")).to_be_visible()
    expect(page.locator("#offer-wizard")).to_contain_text("Шаг 2 из 2")
    page.locator("#offer-schedule").select_option(SCHEDULE_ID)
    page.locator("#offer-expires-at").fill("2026-07-01T17:00")
    page.locator("#offer-end-date").fill("2027-01-06")
    page.locator('input[name="send"]').check()
    page.get_by_test_id("btn-offer-submit").click()

    expect(page.get_by_test_id("region-offer-result")).to_be_visible()
    expect(page.get_by_test_id("offer-result-no")).to_contain_text("OF-")
    accept_input = page.get_by_test_id("input-accept-link")
    accept_link = accept_input.input_value()
    assert re.match(r"^/documents/[0-9a-f-]+\?offer_token=.+$", accept_link), accept_link
    page.context.grant_permissions(["clipboard-read", "clipboard-write"])
    page.get_by_test_id("btn-copy-accept-link").click()
    expect(page.get_by_test_id("btn-copy-accept-link")).to_contain_text("Скопировано")

    parsed = urlsplit(accept_link)
    document_path = parsed.path
    token = parse_qs(parsed.query)["offer_token"][0]
    accept_url = f"{_base_url()}{accept_link}"

    public_context = browser.new_context(
        viewport={"width": 1440, "height": 1000},
        locale="ru-RU",
        timezone_id="Europe/Chisinau",
        reduced_motion="reduce",
    )
    try:
        public = public_context.new_page()
        public.goto(accept_url)
        expect(public.get_by_test_id("page-document")).to_be_visible()
        expect(public.get_by_test_id("region-document-meta")).to_be_visible()
        download = public.get_by_test_id("btn-download-docx")
        expect(download).to_be_visible()
        download_href = download.get_attribute("href") or ""
        assert "format=docx" in download_href and "offer_token=" in download_href
        form = public.get_by_test_id("form-accept-offer")
        expect(form).to_be_visible()
        expect(public.locator("#accept-full-name")).to_have_value("Alexandru Ursu")

        # Negatives: no token, and consent is required by the public accept API.
        no_token = public_context.request.get(f"{_base_url()}{document_path}")
        assert no_token.status == 404
        no_consent = public_context.request.post(
            f"{_base_url()}/api/v1/offers/{token}/accept",
            data={"full_name": "Alexandru Ursu", "consent": False, "locale": "ru"},
            headers={"Idempotency-Key": "e2e-hire-no-consent-0001"},
        )
        assert no_consent.status == 422, no_consent.text()

        repeat = public_context.new_page()
        repeat.goto(accept_url)
        expect(repeat.get_by_test_id("form-accept-offer")).to_be_visible()

        public.locator('input[name="consent"]').check()
        public.get_by_test_id("btn-accept-offer").click()
        expect(public.get_by_test_id("status-accept-pending")).to_have_text("Предложение принято.")
        expect(public.locator("#accept-full-name")).to_be_disabled()
        expect(public.locator('input[name="consent"]')).to_be_disabled()
        expect(public.get_by_test_id("btn-accept-offer")).to_be_disabled()

        # A second browser page accepting the same token gets the 409 "already accepted".
        repeat.locator('input[name="consent"]').check()
        with repeat.expect_response(
            lambda response: (
                response.url.endswith(f"/api/v1/offers/{token}/accept")
                and response.request.method == "POST"
            )
        ) as response_info:
            repeat.get_by_test_id("btn-accept-offer").click()
        assert response_info.value.status == 409
        expect(repeat.get_by_test_id("status-accept-pending")).to_have_text(
            "Это предложение уже принято."
        )

        public.reload()
        expect(public.get_by_test_id("status-accepted")).to_be_visible()
        expect(public.get_by_test_id("form-accept-offer")).to_have_count(0)
    finally:
        public_context.close()

    # Back in the staff session: the candidate is hired.
    goto(page, "/hr/candidates?status=hired")
    hired = page.locator(f'[data-testid="candidate-card-{CANDIDATE_ID}"]')
    expect(hired).to_be_visible()
    expect(hired).to_contain_text("Alexandru Ursu")
    expect(page.locator('[data-testid="candidate-column-hired"]')).to_be_visible()
