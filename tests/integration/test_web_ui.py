"""HTML shell, sign-in and cabinet integration tests (T07 P01/P02, AC-06/AC-08)."""

from __future__ import annotations

import re
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

from staffloop.bootstrap.app import create_app
from staffloop.bootstrap.seed import seed_all
from staffloop.bootstrap.seed.personas import user_id
from staffloop.bootstrap.settings import Settings
from staffloop.core.clock import FixedClock
from tests.integration.support import MigratedDb

pytestmark = pytest.mark.integration

DEMO_INSTANT = datetime(2026, 6, 15, 9, 0, tzinfo=ZoneInfo("Europe/Chisinau"))
EMPLOYEE = 3
HR = 2
DIRECTOR = 1
SECRET = "test-secret-key"


@pytest.fixture
def seeded(migrated_db: MigratedDb) -> MigratedDb:
    seed_all(migrated_db.engine)
    return migrated_db


def web_client(seeded: MigratedDb, *, demo_mode: bool = True) -> TestClient:
    settings = Settings(
        _env_file=None,
        app_env="test",
        secret_key=SECRET,
        database_url=seeded.engine.url.render_as_string(hide_password=False),
        demo_mode=demo_mode,
        offline=True,
        strict_i18n=True,
    )
    app = create_app(settings)
    if demo_mode:
        app.state.clock = FixedClock(DEMO_INSTANT)
    return TestClient(app)


def login(client: TestClient, index: int, *, follow_redirects: bool = False) -> object:
    return client.post(
        "/auth/login",
        data={"mode": "demo", "user_id": str(user_id(index)), "next": "/me"},
        follow_redirects=follow_redirects,
    )


def csrf_token(client: TestClient) -> str:
    response = client.get("/api/v1/me")
    assert response.status_code == 200, response.text
    return str(response.json()["csrf_token"])


def test_root_redirects_anonymous_to_sign_in(seeded: MigratedDb) -> None:
    with web_client(seeded) as client:
        response = client.get("/", follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/auth/login?next=/me"


def test_sign_in_lists_personas_and_marks_the_disabled_hr(seeded: MigratedDb) -> None:
    with web_client(seeded) as client:
        response = client.get("/auth/login")
    assert response.status_code == 200
    assert "text/html" in response.headers["content-type"]
    assert response.headers["cache-control"] == "no-store"
    assert "Vary" in response.headers and "HX-Request" in response.headers["Vary"]
    body = response.text
    assert "Maria Ionescu" in body
    assert "disabled" in body
    assert 'name="password"' in body
    assert 'action="/auth/login"' in body
    assert 'lang="ru"' in body


def test_demo_login_sets_httponly_session_and_redirects(seeded: MigratedDb) -> None:
    with web_client(seeded) as client:
        response = login(client, EMPLOYEE)
        assert response.status_code == 303, response.text
        assert response.headers["location"] == "/me"
        cookie = response.headers["set-cookie"]
        assert "sl_session=" in cookie
        assert "HttpOnly" in cookie
        assert "SameSite=lax" in cookie
        cabinet = client.get("/me")
    assert cabinet.status_code == 200
    assert "Cristina Borta" in cabinet.text
    assert "Обзор" in cabinet.text


def test_cabinet_renders_balances_and_empty_upcoming_state(seeded: MigratedDb) -> None:
    with web_client(seeded) as client:
        login(client, EMPLOYEE)
        response = client.get("/me")
    assert response.status_code == 200
    body = response.text
    assert "Ежегодный отпуск" in body
    assert "Осталось 14 дней" in body
    assert "Ближайших отсутствий нет" in body
    assert 'id="pending-docs"' not in body
    assert 'aria-current="page"' in body


def test_cabinet_redirects_anonymous_to_sign_in(seeded: MigratedDb) -> None:
    with web_client(seeded) as client:
        response = client.get("/me", follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"].startswith("/auth/login?next=")


def test_locale_switch_renders_romanian_and_sets_cookie(seeded: MigratedDb) -> None:
    with web_client(seeded) as client:
        login(client, EMPLOYEE)
        response = client.get("/me?lang=ro")
    assert response.status_code == 200
    assert response.headers["content-language"] == "ro"
    assert 'lang="ro"' in response.text
    assert "Cabinet" in response.text
    assert "sl_locale=ro" in response.headers.get("set-cookie", "")


def test_unknown_locale_renders_a_localized_422_page(seeded: MigratedDb) -> None:
    with web_client(seeded) as client:
        login(client, EMPLOYEE)
        response = client.get("/me?lang=de")
    assert response.status_code == 422
    assert "application/" not in response.headers["content-type"]
    assert "Поддерживаются языки" in response.text


def test_htmx_cabinet_returns_a_partial_without_the_shell(seeded: MigratedDb) -> None:
    with web_client(seeded) as client:
        login(client, EMPLOYEE)
        response = client.get("/me", headers={"HX-Request": "true"})
    assert response.status_code == 200
    assert "<!doctype html>" not in response.text.lower()
    assert 'id="me-header"' in response.text


def test_unknown_fragment_is_422(seeded: MigratedDb) -> None:
    with web_client(seeded) as client:
        login(client, EMPLOYEE)
        response = client.get("/me?fragment=does.not.exist")
    assert response.status_code == 422
    assert "фрагмент" in response.text.lower()


def test_logout_requires_csrf_and_clears_the_cookie(seeded: MigratedDb) -> None:
    with web_client(seeded) as client:
        login(client, EMPLOYEE)
        missing = client.post("/auth/logout", data={}, follow_redirects=False)
        assert missing.status_code == 403
        csrf = csrf_token(client)
        signed_out = client.post("/auth/logout", data={"_csrf": csrf}, follow_redirects=False)
        assert signed_out.status_code == 303
        assert signed_out.headers["location"].startswith("/auth/login?flash=signed_out")
        assert "sl_session=" in signed_out.headers["set-cookie"]
        cabinet = client.get("/me", follow_redirects=False)
    assert cabinet.status_code == 303


def test_demo_login_rejects_a_disabled_hr_account(seeded: MigratedDb) -> None:
    with web_client(seeded) as client:
        response = login(client, HR)
    assert response.status_code == 403
    assert "Учётная запись отключена" in response.text


def test_password_login_error_is_generic(seeded: MigratedDb) -> None:
    with web_client(seeded) as client:
        response = client.post(
            "/auth/login",
            data={
                "mode": "password",
                "email": "nobody@example.invalid",
                "password": "wrong",
                "next": "/me",
            },
            follow_redirects=False,
        )
    assert response.status_code == 401
    assert "Неверная почта или пароль" in response.text


def test_next_is_restricted_to_same_origin_paths(seeded: MigratedDb) -> None:
    with web_client(seeded) as client:
        response = client.post(
            "/auth/login",
            data={
                "mode": "demo",
                "user_id": str(user_id(EMPLOYEE)),
                "next": "https://evil.example/phish",
            },
            follow_redirects=False,
        )
    assert response.status_code == 303
    assert response.headers["location"] == "/me"


def test_security_headers_are_present(seeded: MigratedDb) -> None:
    with web_client(seeded) as client:
        response = client.get("/auth/login")
    csp = response.headers["content-security-policy"]
    assert "default-src 'self'" in csp
    assert "frame-ancestors 'none'" in csp
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["referrer-policy"] == "no-referrer"


def test_director_shell_renders_the_demo_switcher(seeded: MigratedDb) -> None:
    with web_client(seeded) as client:
        login(client, DIRECTOR)
        response = client.get("/me")
    assert response.status_code == 200
    assert 'id="demo-user"' in response.text
    assert "Демо" in response.text


def test_cabinet_html_does_not_leak_raw_translation_keys(seeded: MigratedDb) -> None:
    with web_client(seeded) as client:
        login(client, EMPLOYEE)
        body = client.get("/me").text
    assert not re.search(r"\{\{|\}\}", body)
    assert "nav.cabinet" not in body
    assert "cabinet." not in body


def test_requests_page_separates_history_and_creation_views(seeded: MigratedDb) -> None:
    with web_client(seeded) as client:
        login(client, EMPLOYEE)
        response = client.get("/me/requests")
        leave_view = client.get("/me/requests?view=leave")
        sick_view = client.get("/me/requests?view=sick")
    assert response.status_code == 200
    assert 'id="requests-list"' in response.text
    assert 'id="new"' not in response.text
    assert leave_view.status_code == 200
    assert "Запросить отпуск" in leave_view.text
    assert 'id="new"' in leave_view.text
    assert 'name="_csrf"' in leave_view.text
    assert 'name="_idempotency_key"' in leave_view.text
    assert sick_view.status_code == 200
    assert "Сообщить о больничном" in sick_view.text
    assert 'id="sick"' in sick_view.text


def _leave_form(client: TestClient, **overrides: str) -> dict[str, str]:
    csrf = csrf_token(client)
    data = {
        "_csrf": csrf,
        "_idempotency_key": "web-leave-request-0001",
        "absence_type": "annual",
        "start_date": "2026-08-10",
        "end_date": "2026-08-12",
        "unit": "",
        "reason": "Family matters",
    }
    data.update(overrides)
    return data


def test_leave_submission_redirects_to_the_result_panel(seeded: MigratedDb) -> None:
    with web_client(seeded) as client:
        login(client, EMPLOYEE)
        response = client.post("/me/requests", data=_leave_form(client), follow_redirects=False)
        assert response.status_code == 303, response.text
        location = response.headers["location"]
        assert "/me/requests?created=" in location
        result = client.get(location)
    assert result.status_code == 200
    assert "Результат заявки" in result.text
    assert "REQ-" in result.text


def test_leave_submission_requires_csrf(seeded: MigratedDb) -> None:
    with web_client(seeded) as client:
        login(client, EMPLOYEE)
        data = _leave_form(client, _csrf="wrong-token")
        response = client.post("/me/requests", data=data, follow_redirects=False)
    assert response.status_code == 403
    assert "csrf" in response.text.lower() or "Форма устарела" in response.text


def test_leave_submission_renders_a_field_error(seeded: MigratedDb) -> None:
    with web_client(seeded) as client:
        login(client, EMPLOYEE)
        data = _leave_form(client, start_date="2026-08-13", end_date="2026-08-12")
        response = client.post("/me/requests", data=data, follow_redirects=False)
    assert response.status_code == 422
    assert "Дата окончания раньше даты начала" in response.text


def test_sick_submission_shows_the_pay_split(seeded: MigratedDb) -> None:
    with web_client(seeded) as client:
        login(client, EMPLOYEE)
        csrf = csrf_token(client)
        response = client.post(
            "/me/sick",
            data={
                "_csrf": csrf,
                "_idempotency_key": "web-sick-request-0001",
                "start_date": "2026-06-22",
                "end_date": "2026-06-24",
                "certificate_number": "MC-2026-0001",
                "issued_on": "2026-06-22",
                "issued_by": "Family doctor",
                "note": "",
            },
            follow_redirects=False,
        )
        assert response.status_code == 303, response.text
        result = client.get(response.headers["location"])
    assert result.status_code == 200
    assert "Распределение оплаты" in result.text
    assert "Работодатель, дней" in result.text


def test_my_calendar_renders_the_month_grid(seeded: MigratedDb) -> None:
    with web_client(seeded) as client:
        login(client, EMPLOYEE)
        response = client.get("/me/calendar")
    assert response.status_code == 200
    assert "июнь 2026" in response.text
    assert "calendar-week" in response.text
    assert "Праздник" in response.text
    assert 'aria-current="date"' in response.text


def test_my_calendar_rejects_an_invalid_month(seeded: MigratedDb) -> None:
    with web_client(seeded) as client:
        login(client, EMPLOYEE)
        response = client.get("/me/calendar?month=2026-13")
    assert response.status_code == 422
    assert "Поддерживаются языки" not in response.text


def test_my_calendar_rejects_a_non_numeric_month(seeded: MigratedDb) -> None:
    with web_client(seeded) as client:
        login(client, EMPLOYEE)
        response = client.get("/me/calendar?month=not-a-month")
    assert response.status_code == 422


def test_team_calendar_renders_the_heatmap_for_a_manager(seeded: MigratedDb) -> None:
    with web_client(seeded) as client:
        login(client, 4)
        response = client.get("/manager/team-calendar")
    assert response.status_code == 200
    assert "Календарь команды" in response.text
    assert "Цель по присутствию" in response.text
    assert "calendar-heat" in response.text


def test_team_calendar_is_forbidden_for_an_employee(seeded: MigratedDb) -> None:
    with web_client(seeded) as client:
        login(client, EMPLOYEE)
        response = client.get("/manager/team-calendar")
    assert response.status_code == 403
    assert "Недостаточно прав" in response.text


def _create_leave(client: TestClient, *, key: str, start: str, end: str) -> str:
    csrf = csrf_token(client)
    response = client.post(
        "/me/requests",
        data={
            "_csrf": csrf,
            "_idempotency_key": key,
            "absence_type": "annual",
            "start_date": start,
            "end_date": end,
            "unit": "",
            "reason": "Web UI test",
        },
        follow_redirects=False,
    )
    assert response.status_code == 303, response.text
    return response.headers["location"].split("created=", 1)[1].split("&", 1)[0]


def test_manager_inbox_lists_a_routed_request(seeded: MigratedDb) -> None:
    with web_client(seeded) as client:
        login(client, 8)
        _create_leave(client, key="web-manager-inbox-0001", start="2026-08-03", end="2026-08-17")
        login(client, 4)
        response = client.get("/manager/inbox")
    assert response.status_code == 200
    assert "Sergiu Rotaru" in response.text
    assert "Сохранить решение" in response.text
    assert 'name="expected_version"' in response.text
    assert "Входящие" in response.text
    assert "Календарь команды" in response.text


def test_manager_can_approve_a_routed_request(seeded: MigratedDb) -> None:
    with web_client(seeded) as client:
        login(client, 8)
        created = _create_leave(
            client, key="web-manager-decide-0001", start="2026-10-12", end="2026-10-26"
        )
        login(client, 4)
        inbox = client.get("/manager/inbox")
        body = inbox.text
        assert created in body
        import re as _re

        version = _re.search(r'name="expected_version" value="(\d+)"', body)
        assert version is not None
        csrf = csrf_token(client)
        response = client.post(
            f"/manager/requests/{created}/decide",
            data={
                "_csrf": csrf,
                "_idempotency_key": "web-manager-decide-0001",
                "decision": "approve",
                "comment": "",
                "alternative_id": "",
                "expected_version": version.group(1),
            },
            follow_redirects=False,
        )
    assert response.status_code == 303, response.text
    assert "flash=request_decided" in response.headers["location"]


def test_trace_viewer_renders_a_stored_trace(seeded: MigratedDb) -> None:
    with web_client(seeded) as client:
        login(client, 8)
        created = _create_leave(
            client, key="web-trace-viewer-0001", start="2026-09-07", end="2026-09-21"
        )
        response = client.get(f"/requests/{created}/trace")
    assert response.status_code == 200
    assert "Снимок фактов" in response.text
    assert "Оценённые правила" in response.text
    assert "Сырой JSON трассы" in response.text
    assert "REPLAY_OK" in response.text or "Проверено" in response.text


def test_trace_is_not_readable_by_an_unrelated_employee(seeded: MigratedDb) -> None:
    with web_client(seeded) as client:
        login(client, 8)
        created = _create_leave(
            client, key="web-trace-private-0001", start="2026-10-12", end="2026-10-26"
        )
        login(client, 10)
        response = client.get(f"/requests/{created}/trace")
    assert response.status_code == 404
    assert "Не найдено" in response.text


def test_demo_panel_renders_for_the_operator(seeded: MigratedDb) -> None:
    with web_client(seeded) as client:
        login(client, DIRECTOR)
        response = client.get("/me")
    assert response.status_code == 200
    assert 'id="demo-bar"' in response.text
    assert "Демо ·" in response.text
    assert 'action="/demo/clock"' in response.text


def test_demo_ledger_lists_counters_and_reset(seeded: MigratedDb) -> None:
    with web_client(seeded) as client:
        login(client, DIRECTOR)
        response = client.get("/demo/ledger")
    assert response.status_code == 200
    assert "Автоматика и люди" in response.text
    assert "Решения автоматики" in response.text
    assert "Журнал демо" in response.text
    assert "Сброс демо" in response.text
    assert "Демо-пользователи" in response.text


def test_demo_ledger_is_forbidden_for_an_employee(seeded: MigratedDb) -> None:
    with web_client(seeded) as client:
        login(client, EMPLOYEE)
        response = client.get("/demo/ledger")
    assert response.status_code == 403


def test_demo_clock_advances_the_virtual_day(seeded: MigratedDb) -> None:
    from datetime import UTC

    from sqlalchemy import text as _text

    with seeded.engine.connect() as connection:
        seeded_instant = connection.execute(
            _text("SELECT clock_instant FROM demo_state")
        ).scalar_one()
    offset = int((seeded_instant - datetime.now(UTC)).total_seconds()) + 86400
    with web_client(seeded) as client:
        login(client, DIRECTOR)
        csrf = csrf_token(client)
        response = client.post(
            "/demo/clock",
            data={
                "_csrf": csrf,
                "_idempotency_key": "web-demo-clock-0001",
                "offset_seconds": str(offset),
            },
            follow_redirects=False,
        )
        assert response.status_code == 303
        with seeded.engine.connect() as connection:
            instant = connection.execute(_text("SELECT clock_instant FROM demo_state")).scalar_one()
    assert instant.date().isoformat() == "2026-06-16"


def test_demo_toggle_user_disables_the_account(seeded: MigratedDb) -> None:
    with web_client(seeded) as client:
        login(client, DIRECTOR)
        csrf = csrf_token(client)
        response = client.post(
            f"/demo/toggle-user/{user_id(6)}",
            data={
                "_csrf": csrf,
                "_idempotency_key": "web-demo-toggle-0001",
                "active": "false",
                "reason": "AC-06 rehearsal",
            },
            follow_redirects=False,
        )
        assert response.status_code == 303
        disabled_login = login(client, 6)
    assert disabled_login.status_code == 403
    assert "Учётная запись отключена" in disabled_login.text


def test_demo_reset_returns_to_sign_in(seeded: MigratedDb) -> None:
    with web_client(seeded) as client:
        login(client, DIRECTOR)
        csrf = csrf_token(client)
        response = client.post(
            "/demo/reset",
            data={
                "_csrf": csrf,
                "_idempotency_key": "web-demo-reset-0001",
                "confirm": "true",
                "seed_profile": "demo",
                "reason": "test reset",
            },
            follow_redirects=False,
        )
    assert response.status_code == 303
    assert response.headers["location"].startswith("/auth/login?flash=demo_reset")


def test_auto_approved_request_appears_in_the_veto_strip(seeded: MigratedDb) -> None:
    with web_client(seeded) as client:
        login(client, 7)
        created = _create_leave(
            client, key="web-veto-strip-0001", start="2026-11-09", end="2026-11-11"
        )
        login(client, 4)
        response = client.get("/manager/inbox")
    assert response.status_code == 200
    assert created in response.text
    assert "Согласовано автоматически" in response.text
    assert 'value="veto"' in response.text


def test_pages_render_in_romanian_and_english(seeded: MigratedDb) -> None:
    with web_client(seeded) as client:
        login(client, EMPLOYEE)
        for lang in ("ro", "en"):
            for path in ("/me", "/me/requests", "/me/calendar"):
                response = client.get(f"{path}?lang={lang}")
                assert response.status_code == 200, (path, lang, response.text[:400])
                assert f'lang="{lang}"' in response.text
    with web_client(seeded) as client:
        login(client, 4)
        for lang in ("ro", "en"):
            response = client.get(f"/manager/inbox?lang={lang}")
            assert response.status_code == 200
    with web_client(seeded) as client:
        login(client, DIRECTOR)
        for lang in ("ro", "en"):
            response = client.get(f"/demo/ledger?lang={lang}")
            assert response.status_code == 200


def test_accountant_calendar_renders_without_an_employee_record(seeded: MigratedDb) -> None:
    with web_client(seeded) as client:
        login(client, 12)
        response = client.get("/me/calendar")
    assert response.status_code == 200
    assert "В этом месяце отсутствий нет" in response.text


def test_stale_decision_renders_a_conflict(seeded: MigratedDb) -> None:
    with web_client(seeded) as client:
        login(client, 8)
        created = _create_leave(
            client, key="web-stale-decision-0001", start="2026-10-19", end="2026-11-02"
        )
        login(client, 4)
        csrf = csrf_token(client)
        response = client.post(
            f"/manager/requests/{created}/decide",
            data={
                "_csrf": csrf,
                "_idempotency_key": "web-stale-decision-0001",
                "decision": "approve",
                "comment": "",
                "alternative_id": "",
                "expected_version": "99",
            },
            follow_redirects=False,
        )
    assert response.status_code == 409
    assert "Сохранить решение" in response.text
    assert "Решение не сохранено" in response.text


def test_requests_page_explains_when_self_service_is_not_available(seeded: MigratedDb) -> None:
    with web_client(seeded) as client:
        login(client, 12)
        response = client.get("/me/requests")
    assert response.status_code == 200
    assert "нет доступа к личным заявкам" in response.text
    assert '<form method="post" action="/me/requests"' not in response.text


def test_sick_form_errors_render_in_the_sick_card(seeded: MigratedDb) -> None:
    with web_client(seeded) as client:
        login(client, EMPLOYEE)
        csrf = csrf_token(client)
        response = client.post(
            "/me/sick",
            data={
                "_csrf": csrf,
                "_idempotency_key": "web-sick-invalid-0001",
                "start_date": "",
                "end_date": "",
                "certificate_number": "",
                "issued_on": "",
                "issued_by": "",
                "note": "",
            },
            follow_redirects=False,
        )
    assert response.status_code == 422
    assert "Проверьте заявку" in response.text
    assert 'id="sick-form-errors"' in response.text
    assert 'id="requests-form-errors"' not in response.text


def test_demo_panel_fragment_renders(seeded: MigratedDb) -> None:
    with web_client(seeded) as client:
        login(client, DIRECTOR)
        response = client.get("/demo/ledger?fragment=demo.panel")
    assert response.status_code == 200
    assert 'id="demo-bar"' in response.text
    assert "<!doctype html>" not in response.text.lower()


def test_non_operator_cannot_reset_the_demo(seeded: MigratedDb) -> None:
    with web_client(seeded) as client:
        login(client, EMPLOYEE)
        csrf = csrf_token(client)
        response = client.post(
            "/demo/reset",
            data={
                "_csrf": csrf,
                "_idempotency_key": "web-demo-reset-denied-0001",
                "confirm": "true",
                "seed_profile": "demo",
                "reason": "attempt",
            },
            follow_redirects=False,
        )
    assert response.status_code == 403
    assert "Недостаточно прав" in response.text


def test_demo_endpoints_are_404_when_demo_mode_is_disabled(seeded: MigratedDb) -> None:
    with web_client(seeded) as auth_client:
        login(auth_client, DIRECTOR)
        session_cookie = auth_client.cookies.get("sl_session")
    with web_client(seeded, demo_mode=False) as client:
        client.cookies.set("sl_session", session_cookie)
        response = client.get("/demo/ledger")
    assert response.status_code == 404
    assert "Не найдено" in response.text


def test_owner_cannot_read_a_foreign_request_detail(seeded: MigratedDb) -> None:
    from uuid import UUID as _UUID

    request_id = _UUID("14000000-0000-4000-8000-000000000005")
    with web_client(seeded) as client:
        login(client, 14)
        response = client.get(f"/me/requests?created={request_id}")
    assert response.status_code == 403
    assert "REQ-2026-0005" not in response.text
    assert "Распределение оплаты" not in response.text


def test_demo_clock_replay_does_not_duplicate_the_side_effect(seeded: MigratedDb) -> None:
    from datetime import UTC

    from sqlalchemy import text as _text

    with seeded.engine.connect() as connection:
        seeded_instant = connection.execute(
            _text("SELECT clock_instant FROM demo_state")
        ).scalar_one()
    offset = int((seeded_instant - datetime.now(UTC)).total_seconds()) + 86400
    with web_client(seeded) as client:
        login(client, DIRECTOR)
        csrf = csrf_token(client)
        payload = {
            "_csrf": csrf,
            "_idempotency_key": "web-demo-clock-replay-0001",
            "offset_seconds": str(offset),
        }
        first = client.post("/demo/clock", data=payload, follow_redirects=False)
        second = client.post("/demo/clock", data=payload, follow_redirects=False)
        assert first.status_code == 303
        assert second.status_code == 303
        with seeded.engine.connect() as connection:
            count = connection.execute(
                _text("SELECT COUNT(*) FROM audit_logs WHERE action = 'demo.clock_set'")
            ).scalar_one()
    assert count == 1


def test_htmx_form_can_submit_with_csrf_and_idempotency_headers(seeded: MigratedDb) -> None:
    with web_client(seeded) as client:
        login(client, EMPLOYEE)
        csrf = csrf_token(client)
        response = client.post(
            "/me/requests",
            data={
                "absence_type": "annual",
                "start_date": "2026-11-23",
                "end_date": "2026-11-25",
                "unit": "",
                "reason": "Header contract",
            },
            headers={
                "HX-Request": "true",
                "X-CSRF-Token": csrf,
                "Idempotency-Key": "web-header-contract-0001",
            },
            follow_redirects=False,
        )
    assert response.status_code == 204
    assert "/me/requests?created=" in response.headers["hx-redirect"]
    assert "requests:changed" in response.headers["hx-trigger"]


def test_owner_cannot_open_self_service_pages(seeded: MigratedDb) -> None:
    with web_client(seeded) as client:
        login(client, 14)
        requests_page = client.get("/me/requests")
        calendar_page = client.get("/me/calendar")
        inbox_page = client.get("/manager/inbox")
    assert requests_page.status_code == 403
    assert calendar_page.status_code == 403
    assert inbox_page.status_code == 403


def test_demo_clock_change_keeps_the_operator_signed_in(seeded: MigratedDb) -> None:
    with web_client(seeded) as client:
        login(client, DIRECTOR)
        csrf = csrf_token(client)
        response = client.post(
            "/demo/clock",
            data={
                "_csrf": csrf,
                "_idempotency_key": "web-demo-clock-session-0001",
                "offset_seconds": "86400",
            },
            follow_redirects=False,
        )
        assert response.status_code == 303
        assert client.get("/me").status_code == 200
        assert client.get("/demo/ledger").status_code == 200


def test_locale_switch_persists_on_the_user_and_renders_romanian(seeded: MigratedDb) -> None:
    from sqlalchemy import text

    with web_client(seeded) as client:
        login(client, EMPLOYEE)
        csrf = csrf_token(client)
        response = client.post(
            "/ui/locale",
            data={"locale": "ro", "_csrf": csrf},
            follow_redirects=False,
        )
        assert response.status_code == 204
        assert "sl_locale=ro" in response.headers["set-cookie"]
        page = client.get("/me")
        assert page.status_code == 200
        assert 'lang="ro"' in page.text
        assert "Cabinet" in page.text
    with seeded.engine.connect() as connection:
        locale = connection.execute(
            text("SELECT preferred_locale FROM users WHERE id = :user"),
            {"user": user_id(EMPLOYEE)},
        ).scalar_one()
        audit = connection.execute(
            text("SELECT count(*) FROM audit_logs WHERE action = 'user.locale_changed'")
        ).scalar_one()
    assert locale == "ro"
    assert audit == 1


def test_locale_switch_allows_anonymous_cookie_only(seeded: MigratedDb) -> None:
    with web_client(seeded) as client:
        response = client.post("/ui/locale", data={"locale": "en"})
        assert response.status_code == 204
        page = client.get("/auth/login")
    assert 'lang="en"' in page.text
    assert "Sign in" in page.text


def test_locale_switch_rejects_unknown_locale_and_missing_csrf(seeded: MigratedDb) -> None:
    with web_client(seeded) as client:
        invalid = client.post("/ui/locale", data={"locale": "de"})
        assert invalid.status_code == 422
        login(client, EMPLOYEE)
        missing = client.post("/ui/locale", data={"locale": "ro"})
        assert missing.status_code == 403
        assert "csrf" in missing.text.lower() or "Форма устарела" in missing.text


def test_workspace_pages_render_mock_sections_for_an_employee(seeded: MigratedDb) -> None:
    with web_client(seeded) as client:
        login(client, EMPLOYEE)
        profile = client.get("/me/profile")
        directory = client.get("/directory?q=Olga")
        payroll = client.get("/me/payroll")
        growth = client.get("/me/growth")
        schedule = client.get("/me/schedule")
        events = client.get("/company/events?kind=people")
    assert profile.status_code == 200
    assert "Мой профиль" in profile.text
    assert "cristina.borta@example.invalid" in profile.text
    assert 'data-mock="true"' not in profile.text
    assert directory.status_code == 200
    assert "Olga Bejan" in directory.text
    assert "Victor Spinei" not in directory.text
    assert payroll.status_code == 200 and "Расчётные листы" in payroll.text
    assert growth.status_code == 200 and "План развития" in growth.text
    assert schedule.status_code == 200 and "Моё расписание" in schedule.text
    assert events.status_code == 200 and "Wellbeing" in events.text
    assert "quarterly townhall" not in events.text


def test_directory_person_is_404_for_an_unknown_slug(seeded: MigratedDb) -> None:
    with web_client(seeded) as client:
        login(client, EMPLOYEE)
        response = client.get("/directory/nobody")
    assert response.status_code == 404


def test_role_desks_enforce_roles_and_render_for_allowed_users(seeded: MigratedDb) -> None:
    with web_client(seeded) as client:
        login(client, EMPLOYEE)
        assert client.get("/manager/team").status_code == 403
        assert client.get("/hr/workspace").status_code == 403
        assert client.get("/finance/overview").status_code == 403
        assert client.get("/company/overview").status_code == 403
        login(client, 4)
        team = client.get("/manager/team")
        assert team.status_code == 200
        assert "Моя команда" in team.text
        assert "Открыть входящие" in team.text
        login(client, 1)
        assert client.get("/company/overview").status_code == 200
        assert client.get("/hr/workspace").status_code == 200
        assert client.get("/finance/overview").status_code == 200
        login(client, 12)
        finance = client.get("/finance/overview")
        assert finance.status_code == 200
        assert "Финансовый обзор" in finance.text


def test_overview_has_grouped_sidebar_and_mock_banner(seeded: MigratedDb) -> None:
    with web_client(seeded) as client:
        login(client, EMPLOYEE)
        response = client.get("/me")
    assert response.status_code == 200
    assert "Рабочее пространство" in response.text
    assert "Развитие и оплата" in response.text
    assert 'id="quick-actions"' in response.text
    assert response.text.count('id="requests-summary"') == 1
    assert response.text.count('id="upcoming"') == 1


def test_personal_calendar_day_fragment_exposes_reason(seeded: MigratedDb) -> None:
    with web_client(seeded) as client:
        login(client, 8)
        response = client.get("/me/calendar?month=2026-06&day=2026-06-15&fragment=calendar.day")
    assert response.status_code == 200
    assert "calendar-day-panel" not in response.text
    assert "Больничный" in response.text
    assert "Выбранный день" in response.text


def test_personal_calendar_has_full_holiday_label(seeded: MigratedDb) -> None:
    with web_client(seeded) as client:
        login(client, 3)
        response = client.get("/me/calendar")
    assert response.status_code == 200
    assert "Международный день защиты детей" in response.text
    assert "calendar-event--holiday" in response.text
    assert "Ежегодный отпуск" in response.text
