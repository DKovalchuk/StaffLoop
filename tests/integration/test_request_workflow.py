"""Request workflow integration: submit, trace, outbox, notifications and idempotency (T06)."""

from __future__ import annotations

from datetime import date, datetime
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from staffloop.bootstrap.app import create_app
from staffloop.bootstrap.seed import seed_all
from staffloop.bootstrap.seed.personas import ORG_ID, user_id
from staffloop.bootstrap.settings import Settings
from staffloop.core.clock import FixedClock
from staffloop.infrastructure.db.uow import SqlUnitOfWorkFactory
from tests.integration.support import MigratedDb

pytestmark = [pytest.mark.integration, pytest.mark.acceptance]

DEMO = datetime(2026, 6, 15, 9, 0, tzinfo=ZoneInfo("Europe/Chisinau"))
EMPLOYEE = 7


@pytest.fixture
def seeded(migrated_db: MigratedDb) -> MigratedDb:
    seed_all(migrated_db.engine)
    return migrated_db


def client_for(seeded: MigratedDb) -> TestClient:
    settings = Settings(
        _env_file=None,
        app_env="test",
        secret_key="test-secret-key",
        database_url=seeded.engine.url.render_as_string(hide_password=False),
        demo_mode=True,
        offline=True,
    )
    app = create_app(settings)
    app.state.clock = FixedClock(DEMO)
    return TestClient(app)


def login(client: TestClient, index: int) -> str:
    response = client.post(
        "/api/v1/auth/login", json={"mode": "demo", "user_id": str(user_id(index))}
    )
    assert response.status_code == 200, response.text
    return response.json()["csrf_token"]


def headers(csrf: str, key: str) -> dict[str, str]:
    return {"X-CSRF-Token": csrf, "Idempotency-Key": key}


def count(engine: object, table: str, where: str = "true") -> int:
    with engine.connect() as connection:  # type: ignore[attr-defined]
        return int(
            connection.execute(text(f"SELECT count(*) FROM {table} WHERE {where}")).scalar_one()
        )


def test_three_day_annual_leave_is_auto_approved_with_trace_and_outbox(
    seeded: MigratedDb,
) -> None:
    before = {
        "requests": count(seeded.engine, "requests"),
        "traces": count(seeded.engine, "decision_traces"),
        "absences": count(seeded.engine, "absences"),
        "outbox": count(seeded.engine, "outbox_events"),
        "notifications": count(seeded.engine, "notifications"),
    }
    with seeded.engine.connect() as connection:
        balance_before = connection.execute(
            text(
                "SELECT pending_days, used_days FROM leave_balances b "
                "JOIN absence_types t ON t.id = b.absence_type_id "
                "WHERE t.code = 'annual' AND b.employee_id = "
                "(SELECT id FROM employees WHERE person_id = "
                "(SELECT person_id FROM users WHERE id = :user) LIMIT 1)"
            ),
            {"user": user_id(EMPLOYEE)},
        ).one()
    with client_for(seeded) as client:
        csrf = login(client, EMPLOYEE)
        response = client.post(
            "/api/v1/me/requests",
            json={
                "absence_type": "annual",
                "start_date": "2026-08-10",
                "end_date": "2026-08-12",
                "reason": "integration test leave",
            },
            headers=headers(csrf, "leave-request-int-0001"),
        )

        assert response.status_code == 201, response.text
        body = response.json()
        assert body["request"]["status"] == "auto_approved"
        assert body["evaluation"]["outcome"] == "auto_approve"
        assert body["evaluation"]["alternatives"] == []
        trace_id = body["evaluation"]["trace_id"]
        absence_id = body["request"]["absence_id"]
        assert absence_id is not None

        assert count(seeded.engine, "requests") == before["requests"] + 1
        assert count(seeded.engine, "decision_traces") == before["traces"] + 1
        assert count(seeded.engine, "absences") == before["absences"] + 1
        assert count(seeded.engine, "outbox_events") > before["outbox"]
        assert count(seeded.engine, "notifications") > before["notifications"]
        with seeded.engine.connect() as connection:
            balance = connection.execute(
                text(
                    "SELECT pending_days, used_days FROM leave_balances b "
                    "JOIN absence_types t ON t.id = b.absence_type_id "
                    "WHERE t.code = 'annual' AND b.employee_id = "
                    "(SELECT id FROM employees WHERE person_id = "
                    "(SELECT person_id FROM users WHERE id = :user) LIMIT 1)"
                ),
                {"user": user_id(EMPLOYEE)},
            ).one()
            assert balance.pending_days == balance_before.pending_days
            assert balance.used_days == balance_before.used_days + 3

        trace = client.get(f"/api/v1/requests/{body['request']['id']}/trace")
        assert trace.status_code == 200, trace.text
        trace_body = trace.json()
        assert trace_body["trace_id"] == trace_id
        assert trace_body["facts_hash"]
        assert trace_body["facts"]["request.absence_type"] == "annual"
        assert trace_body["replayable"] is True

        replay = client.post(
            "/api/v1/me/requests",
            json={
                "absence_type": "annual",
                "start_date": "2026-08-10",
                "end_date": "2026-08-12",
                "reason": "integration test leave",
            },
            headers=headers(csrf, "leave-request-int-0001"),
        )
        assert replay.status_code == 201, replay.text
        assert replay.headers["Idempotency-Replayed"] == "true"
        assert replay.json()["request"]["id"] == body["request"]["id"]
        assert count(seeded.engine, "requests") == before["requests"] + 1


def submit(client: TestClient, csrf: str, key: str, start: str, end: str, absence: str = "annual"):
    return client.post(
        "/api/v1/me/requests",
        json={
            "absence_type": absence,
            "start_date": start,
            "end_date": end,
            "reason": "integration test",
        },
        headers=headers(csrf, key),
    )


def test_four_day_leave_routes_to_manager_and_approval_materializes(seeded: MigratedDb) -> None:
    with client_for(seeded) as client:
        employee_csrf = login(client, EMPLOYEE)
        created = submit(client, employee_csrf, "four-day-int-0001", "2026-08-17", "2026-08-20")
        assert created.status_code == 201, created.text
        body = created.json()
        assert body["request"]["status"] == "pending_manager"
        assert body["request"]["current_approver_user_id"] == str(user_id(4))

        inbox = client.get("/api/v1/manager/inbox")
        # the employee is not a manager; the endpoint is forbidden, not empty
        assert inbox.status_code == 403

        manager_csrf = login(client, 4)
        inbox = client.get("/api/v1/manager/inbox")
        assert inbox.status_code == 200, inbox.text
        assert any(item["request"]["id"] == body["request"]["id"] for item in inbox.json()["items"])

        decided = client.post(
            f"/api/v1/manager/requests/{body['request']['id']}/decide",
            json={
                "decision": "approve",
                "comment": "coverage confirmed",
                "expected_version": body["request"]["version"],
            },
            headers=headers(manager_csrf, "four-day-decide-0001"),
        )
        assert decided.status_code == 200, decided.text
        assert decided.json()["request"]["status"] == "materialized"
        assert decided.json()["absence"]["id"]
        assert count(seeded.engine, "approvals", "status = 'approved'") >= 1


def test_manager_veto_releases_the_reservation_and_cancels_the_absence(seeded: MigratedDb) -> None:
    with client_for(seeded) as client:
        employee_csrf = login(client, EMPLOYEE)
        created = submit(client, employee_csrf, "veto-int-0001", "2026-08-10", "2026-08-12")
        assert created.status_code == 201, created.text
        body = created.json()
        assert body["request"]["status"] == "auto_approved"
        request_id = body["request"]["id"]
        absence_id = body["request"]["absence_id"]

        manager_csrf = login(client, 4)
        vetoed = client.post(
            f"/api/v1/manager/requests/{request_id}/decide",
            json={
                "decision": "veto",
                "comment": "coverage risk",
                "expected_version": body["request"]["version"],
            },
            headers=headers(manager_csrf, "veto-decide-0001"),
        )
        assert vetoed.status_code == 200, vetoed.text
        assert vetoed.json()["request"]["status"] == "vetoed"
        with seeded.engine.connect() as connection:
            status = connection.execute(
                text("SELECT status FROM absences WHERE id = :id"), {"id": absence_id}
            ).scalar_one()
            assert status == "cancelled"
            balance = connection.execute(
                text(
                    "SELECT b.pending_days, b.used_days FROM leave_balances b "
                    "JOIN absence_types t ON t.id = b.absence_type_id "
                    "WHERE t.code = 'annual' AND b.employee_id = :employee"
                ),
                {"employee": body["request"]["subject_employee_id"]},
            ).one()
            assert balance.pending_days == 0
            assert balance.used_days == 4


def test_sick_record_has_no_approval_and_writes_payroll_rows(seeded: MigratedDb) -> None:
    with client_for(seeded) as client:
        csrf = login(client, EMPLOYEE)
        response = client.post(
            "/api/v1/me/sick",
            json={
                "start_date": "2026-09-07",
                "end_date": "2026-09-11",
                "medical_certificate": {"number": "MC-2026-001", "issued_on": "2026-09-06"},
            },
            headers=headers(csrf, "sick-int-0001"),
        )

        assert response.status_code == 201, response.text
        body = response.json()
        assert body["request"]["status"] == "recorded"
        assert body["split"]["employer_paid_days"] == 5
        assert body["split"]["cnas_paid_days"] == 0
        assert body["coverage_alert"]["status"] in {"covered", "uncovered"}
        assert count(seeded.engine, "approvals") == 4
        with seeded.engine.connect() as connection:
            rows = connection.execute(
                text(
                    "SELECT pay_code, days FROM payroll_export_rows "
                    "WHERE absence_id = :absence ORDER BY pay_code"
                ),
                {"absence": body["absence"]["id"]},
            ).all()
            assert [(row.pay_code, float(row.days)) for row in rows] == [("SICK_ER", 5.0)]
            absence_row = connection.execute(
                text(
                    "SELECT pay_split, recorded_by_user_id, recorded_at "
                    "FROM absences WHERE id = :absence"
                ),
                {"absence": body["absence"]["id"]},
            ).one()
            assert absence_row.pay_split["employer_days"] == "5"
            assert absence_row.recorded_by_user_id is not None
            assert absence_row.recorded_at is not None


def test_sick_cap_allocates_two_employer_and_three_cnas_days(seeded: MigratedDb) -> None:
    with seeded.engine.connect() as connection:
        employee = connection.execute(
            text(
                "SELECT id FROM employees WHERE person_id = "
                "(SELECT person_id FROM users WHERE id = :user) LIMIT 1"
            ),
            {"user": user_id(EMPLOYEE)},
        ).scalar_one()
    with seeded.engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO payroll_export_rows "
                "(id, organization_id, employee_id, export_kind, period_month, pay_code, "
                " days, hours, generated_at, created_at, updated_at) "
                "VALUES (gen_random_uuid(), :org, :employee, 'borderou', '2026-01-01', "
                " 'SICK_ER', 13, 0, now(), now(), now())"
            ),
            {"org": "01000000-0000-4000-8000-000000000001", "employee": employee},
        )
    with client_for(seeded) as client:
        csrf = login(client, EMPLOYEE)
        response = client.post(
            "/api/v1/me/sick",
            json={
                "start_date": "2026-09-07",
                "end_date": "2026-09-11",
                "medical_certificate": {"number": "MC-2026-002", "issued_on": "2026-09-06"},
            },
            headers=headers(csrf, "sick-cap-int-0001"),
        )
        assert response.status_code == 201, response.text
        assert response.json()["split"]["employer_paid_days"] == 2
        assert response.json()["split"]["cnas_paid_days"] == 3


def test_sick_episode_crossing_the_year_uses_two_payroll_periods(seeded: MigratedDb) -> None:
    with seeded.engine.connect() as connection:
        employee = connection.execute(
            text(
                "SELECT id FROM employees WHERE person_id = "
                "(SELECT person_id FROM users WHERE id = :user) LIMIT 1"
            ),
            {"user": user_id(EMPLOYEE)},
        ).scalar_one()
    with seeded.engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO payroll_export_rows "
                "(id, organization_id, employee_id, export_kind, period_month, pay_code, "
                " days, hours, generated_at, created_at, updated_at) "
                "VALUES (gen_random_uuid(), :org, :employee, 'borderou', '2026-01-01', "
                " 'SICK_ER', 15, 0, now(), now(), now())"
            ),
            {"org": "01000000-0000-4000-8000-000000000001", "employee": employee},
        )
    with client_for(seeded) as client:
        csrf = login(client, EMPLOYEE)
        response = client.post(
            "/api/v1/me/sick",
            json={
                "start_date": "2026-12-29",
                "end_date": "2027-01-02",
                "medical_certificate": {"number": "MC-2026-003", "issued_on": "2026-12-28"},
            },
            headers=headers(csrf, "sick-year-int-0001"),
        )
        assert response.status_code == 201, response.text
        assert response.json()["split"]["employer_paid_days"] == 2
        assert response.json()["split"]["cnas_paid_days"] == 3
        with seeded.engine.connect() as connection:
            rows = connection.execute(
                text(
                    "SELECT period_month, pay_code, days FROM payroll_export_rows "
                    "WHERE absence_id = :absence ORDER BY period_month, pay_code"
                ),
                {"absence": response.json()["absence"]["id"]},
            ).all()
            assert [(str(row.period_month), row.pay_code, float(row.days)) for row in rows] == [
                ("2026-12-01", "SICK_CNAS", 3.0),
                ("2027-01-01", "SICK_ER", 2.0),
            ]


def test_self_approval_and_out_of_scope_decisions_are_denied(seeded: MigratedDb) -> None:
    with client_for(seeded) as client:
        manager_csrf = login(client, 4)
        own = submit(client, manager_csrf, "self-int-0001", "2026-08-17", "2026-08-20")
        assert own.status_code == 201, own.text
        denied = client.post(
            f"/api/v1/manager/requests/{own.json()['request']['id']}/decide",
            json={
                "decision": "approve",
                "comment": "self",
                "expected_version": own.json()["request"]["version"],
            },
            headers=headers(manager_csrf, "self-decide-0001"),
        )
        assert denied.status_code == 403, denied.text
        assert denied.json()["code"] in {"sod_self_approval", "sod_route_mismatch"}
        assert (
            count(
                seeded.engine,
                "audit_logs",
                "action = 'request.decide.denied' AND outcome = 'denied'",
            )
            == 1
        )

        finance_csrf = login(client, 13)
        finance = submit(client, finance_csrf, "scope-int-0001", "2026-08-17", "2026-08-20")
        assert finance.status_code == 201, finance.text
        manager_csrf = login(client, 4)
        out_of_scope = client.post(
            f"/api/v1/manager/requests/{finance.json()['request']['id']}/decide",
            json={
                "decision": "approve",
                "comment": "wrong unit",
                "expected_version": finance.json()["request"]["version"],
            },
            headers=headers(manager_csrf, "scope-decide-0001"),
        )
        assert out_of_scope.status_code == 404, out_of_scope.text
        assert (
            count(
                seeded.engine,
                "audit_logs",
                "action = 'request.decide.denied' AND outcome = 'denied'",
            )
            == 2
        )


def test_idempotency_key_reuse_with_a_different_payload_conflicts(seeded: MigratedDb) -> None:
    with client_for(seeded) as client:
        csrf = login(client, EMPLOYEE)
        first = submit(client, csrf, "idem-diff-0001", "2026-08-10", "2026-08-12")
        assert first.status_code == 201, first.text
        second = submit(client, csrf, "idem-diff-0001", "2026-08-17", "2026-08-20")
        assert second.status_code == 409, second.text
        assert second.json()["code"] == "idempotency_key_reused"


def test_outbox_dispatcher_delivers_notifications_and_dead_letters(seeded: MigratedDb) -> None:
    from staffloop.application.platform.dispatch_outbox import DispatchOutbox
    from staffloop.infrastructure.db.uow import SqlUnitOfWorkFactory
    from staffloop.infrastructure.notifications.email import StubEmailSender

    with client_for(seeded) as client:
        csrf = login(client, EMPLOYEE)
        response = submit(client, csrf, "outbox-int-0001", "2026-08-10", "2026-08-12")
        assert response.status_code == 201, response.text

    dispatcher = DispatchOutbox(
        SqlUnitOfWorkFactory(seeded.engine),
        clock=FixedClock(DEMO),
        email_sender=StubEmailSender(),
    )
    report = dispatcher.execute()
    assert report.published >= 1
    assert count(seeded.engine, "notifications", "sent_at IS NOT NULL") >= 1

    with seeded.engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO outbox_events "
                "(id, organization_id, aggregate_type, aggregate_id, event_type, payload, "
                " headers, status, available_at, attempts, max_attempts, created_at, updated_at) "
                "VALUES (gen_random_uuid(), :org, 'notification', gen_random_uuid(), "
                " 'notification.queued', '{\"notification_id\": "
                "\"00000000-0000-4000-8000-000000000000\"}', '{}', 'pending', :now, 0, 1, "
                " :now, :now)"
            ),
            {"org": "01000000-0000-4000-8000-000000000001", "now": DEMO},
        )
    report = dispatcher.execute()
    assert report.dead_lettered == 1
    assert count(seeded.engine, "dead_letter_events") == 1


def test_blackout_conflict_routes_with_three_ranked_alternatives(seeded: MigratedDb) -> None:
    with client_for(seeded) as client:
        csrf = login(client, EMPLOYEE)
        response = submit(client, csrf, "conflict-int-0001", "2026-09-14", "2026-09-16")

        assert response.status_code == 201, response.text
        body = response.json()
        assert body["request"]["status"] == "pending_manager"
        assert body["evaluation"]["outcome"] == "require_manager"
        alternatives = body["evaluation"]["alternatives"]
        assert len(alternatives) == 3
        assert [item["rank"] for item in alternatives] == [1, 2, 3]
        for item in alternatives:
            assert item["date_range"]["start_date"]
            assert item["date_range"]["end_date"]
            assert "coverage_ok" in item
            assert item["reasons"] == ["BLACKOUT_CONFLICT"]

        login(client, 4)
        inbox = client.get("/api/v1/manager/inbox")
        assert inbox.status_code == 200, inbox.text
        item = next(
            entry
            for entry in inbox.json()["items"]
            if entry["request"]["id"] == body["request"]["id"]
        )
        assert [alternative["rank"] for alternative in item["alternatives"]] == [1, 2, 3]


def test_pending_annual_part_counts_towards_the_split_rule(seeded: MigratedDb) -> None:
    with seeded.engine.connect() as connection:
        pending_before = connection.execute(
            text(
                "SELECT b.pending_days FROM leave_balances b "
                "JOIN absence_types t ON t.id = b.absence_type_id "
                "WHERE t.code = 'annual' AND b.employee_id = "
                "(SELECT id FROM employees WHERE person_id = "
                "(SELECT person_id FROM users WHERE id = :user) LIMIT 1)"
            ),
            {"user": user_id(5)},
        ).scalar_one()
    with client_for(seeded) as client:
        csrf = login(client, 5)
        response = submit(client, csrf, "split-int-0001", "2026-08-10", "2026-08-12")

        assert response.status_code == 201, response.text
        body = response.json()
        assert body["request"]["status"] == "rejected"
        assert body["evaluation"]["outcome"] == "reject"
    with seeded.engine.connect() as connection:
        pending_after = connection.execute(
            text(
                "SELECT b.pending_days FROM leave_balances b "
                "JOIN absence_types t ON t.id = b.absence_type_id "
                "WHERE t.code = 'annual' AND b.employee_id = "
                "(SELECT id FROM employees WHERE person_id = "
                "(SELECT person_id FROM users WHERE id = :user) LIMIT 1)"
            ),
            {"user": user_id(5)},
        ).scalar_one()
    assert pending_after == pending_before


def test_supporting_document_ids_must_exist(seeded: MigratedDb) -> None:
    with client_for(seeded) as client:
        csrf = login(client, EMPLOYEE)
        response = client.post(
            "/api/v1/me/requests",
            json={
                "absence_type": "annual",
                "start_date": "2026-08-10",
                "end_date": "2026-08-12",
                "supporting_document_ids": ["11111111-1111-4111-8111-111111111111"],
            },
            headers=headers(csrf, "document-int-0001"),
        )
        assert response.status_code == 422, response.text
        assert response.json()["code"] == "document_not_found"


def test_manager_can_approve_with_a_ranked_alternative(seeded: MigratedDb) -> None:
    with client_for(seeded) as client:
        csrf = login(client, EMPLOYEE)
        created = submit(client, csrf, "alternative-int-0001", "2026-09-14", "2026-09-16")
        assert created.status_code == 201, created.text
        body = created.json()
        assert body["request"]["status"] == "pending_manager"
        alternatives = body["evaluation"]["alternatives"]
        assert len(alternatives) == 3
        selected = alternatives[1]

        manager_csrf = login(client, 4)
        decided = client.post(
            f"/api/v1/manager/requests/{body['request']['id']}/decide",
            json={
                "decision": "approve",
                "comment": "coverage exception approved",
                "alternative_id": selected["id"],
                "expected_version": body["request"]["version"],
            },
            headers=headers(manager_csrf, "alternative-decide-0001"),
        )
        assert decided.status_code == 200, decided.text
        decided_body = decided.json()
        assert decided_body["request"]["status"] == "materialized"
        assert decided_body["request"]["date_range"] == selected["date_range"]
        assert decided_body["selected_alternative"]["rank"] == selected["rank"]


def test_supplied_correlation_id_joins_audit_event_trace_and_outbox(
    seeded: MigratedDb,
) -> None:
    correlation_id = uuid4()
    request_id = "trace-t24-request-0001"
    with client_for(seeded) as client:
        csrf = login(client, EMPLOYEE)
        response = client.post(
            "/api/v1/me/requests",
            json={
                "absence_type": "annual",
                "start_date": "2026-08-10",
                "end_date": "2026-08-12",
            },
            headers={
                **headers(csrf, "t24-correlation-join-0001"),
                "X-Request-ID": request_id,
                "X-Correlation-ID": str(correlation_id),
            },
        )
        assert response.status_code == 201, response.text
        assert response.headers["X-Correlation-ID"] == str(correlation_id)
        request_uuid = response.json()["request"]["id"]

    with seeded.engine.connect() as connection:
        audit = connection.execute(
            text(
                "SELECT request_id, correlation_id FROM audit_logs "
                "WHERE action = 'request.submit' ORDER BY chain_seq DESC LIMIT 1"
            )
        ).one()
        assert audit.request_id == request_id
        assert audit.correlation_id == correlation_id

        trace = connection.execute(
            text("SELECT correlation_id FROM decision_traces WHERE request_id = :request"),
            {"request": request_uuid},
        ).scalar_one()
        assert trace == correlation_id

        event = connection.execute(
            text(
                "SELECT correlation_id, causation_id FROM events "
                "WHERE aggregate_id = :request AND event_type LIKE 'request.%' "
                "ORDER BY recorded_at DESC LIMIT 1"
            ),
            {"request": request_uuid},
        ).one()
        assert event.correlation_id == correlation_id

        outbox_headers = connection.execute(
            text(
                "SELECT headers FROM outbox_events "
                "WHERE aggregate_id = :request AND event_type LIKE 'request.%' "
                "ORDER BY created_at DESC LIMIT 1"
            ),
            {"request": request_uuid},
        ).scalar_one()
        assert outbox_headers["correlation_id"] == str(correlation_id)
        assert "causation_id" in outbox_headers


def test_dispatcher_binds_the_event_correlation_and_a_job_run_id(
    seeded: MigratedDb,
) -> None:
    from structlog.contextvars import get_contextvars

    from staffloop.application.platform.dispatch_outbox import DispatchOutbox
    from staffloop.infrastructure.db.uow import SqlUnitOfWorkFactory
    from staffloop.infrastructure.notifications.email import StubEmailSender

    correlation_id = uuid4()
    captured: dict[str, object] = {}

    def handler(uow: object, event: object) -> None:
        captured.update(dict(get_contextvars()))

    with client_for(seeded) as client:
        csrf = login(client, EMPLOYEE)
        response = client.post(
            "/api/v1/me/requests",
            json={
                "absence_type": "annual",
                "start_date": "2026-08-10",
                "end_date": "2026-08-12",
            },
            headers={
                **headers(csrf, "t24-dispatcher-0001"),
                "X-Correlation-ID": str(correlation_id),
            },
        )
        assert response.status_code == 201, response.text

    dispatcher = DispatchOutbox(
        SqlUnitOfWorkFactory(seeded.engine),
        clock=FixedClock(DEMO),
        email_sender=StubEmailSender(),
        handlers={"request.submitted": handler},
    )
    report = dispatcher.execute()

    assert report.published >= 1
    assert captured["correlation_id"] == str(correlation_id)
    assert captured["job_run_id"]


def test_dispatcher_records_transient_and_unexpected_handler_failures(
    seeded: MigratedDb,
) -> None:
    from staffloop.application.platform.dispatch_outbox import DispatchError, DispatchOutbox
    from staffloop.infrastructure.db.uow import SqlUnitOfWorkFactory
    from staffloop.infrastructure.notifications.email import StubEmailSender

    with seeded.engine.begin() as connection:
        for event_type, max_attempts in (("test.transient", 4), ("test.generic", 1)):
            connection.execute(
                text(
                    "INSERT INTO outbox_events "
                    "(id, organization_id, aggregate_type, aggregate_id, event_type, payload, "
                    " headers, status, available_at, attempts, max_attempts, created_at, "
                    " updated_at) VALUES (gen_random_uuid(), :org, 'test', gen_random_uuid(), "
                    " :event_type, '{}', "
                    "jsonb_build_object('correlation_id', 'test-correlation'), "
                    " 'pending', :now, 0, :attempts, :now, :now)"
                ),
                {
                    "org": "01000000-0000-4000-8000-000000000001",
                    "event_type": event_type,
                    "attempts": max_attempts,
                    "now": DEMO,
                },
            )

    def transient(uow: object, event: object) -> None:
        raise DispatchError("test_transient", transient=True)

    def unexpected(uow: object, event: object) -> None:
        raise RuntimeError("boom")

    dispatcher = DispatchOutbox(
        SqlUnitOfWorkFactory(seeded.engine),
        clock=FixedClock(DEMO),
        email_sender=StubEmailSender(),
        handlers={"test.transient": transient, "test.generic": unexpected},
    )
    report = dispatcher.execute()

    assert report.failed == 2
    assert report.dead_lettered == 1


def _set_first_year_employee(
    seeded: MigratedDb,
    *,
    hire_date: date,
    used: str = "0.00",
    pending: str = "0.00",
) -> None:
    """Move the seeded employee into the first year and clear the annual ledger."""
    with seeded.engine.begin() as connection:
        employee_id = connection.execute(
            text(
                "SELECT id FROM employees WHERE person_id = "
                "(SELECT person_id FROM users WHERE id = :user)"
            ),
            {"user": user_id(EMPLOYEE)},
        ).scalar_one()
        connection.execute(
            text("UPDATE employees SET hire_date = :hire WHERE id = :id"),
            {"hire": hire_date, "id": employee_id},
        )
        connection.execute(
            text(
                "UPDATE leave_balances SET used_days = :used, pending_days = :pending "
                "WHERE employee_id = :id AND absence_type_id = "
                "(SELECT id FROM absence_types WHERE code = 'annual')"
            ),
            {"used": used, "pending": pending, "id": employee_id},
        )


def test_first_year_accrual_gate_is_enforced_at_the_api_boundary(seeded: MigratedDb) -> None:
    _set_first_year_employee(seeded, hire_date=date(2026, 1, 15))
    with client_for(seeded) as client:
        csrf = login(client, EMPLOYEE)

        five_months = submit(client, csrf, "accrual-5m-0001", "2026-06-15", "2026-06-24")
        assert five_months.status_code == 201, five_months.text
        five_body = five_months.json()
        assert five_body["request"]["status"] == "rejected"
        five_trace = client.get(f"/api/v1/requests/{five_body['request']['id']}/trace").json()
        assert five_trace["explanation"] == "FIRST_YEAR_NOT_ELIGIBLE"
        assert five_trace["facts"]["annual.first_year_eligible"] is False
        assert five_trace["facts"]["requester.tenure_months"] == 5
        assert five_trace["facts"]["balance.remaining_amount"] == "0"

        six_months = submit(client, csrf, "accrual-6m-0001", "2026-07-15", "2026-07-29")
        assert six_months.status_code == 201, six_months.text
        six_body = six_months.json()
        assert six_body["request"]["status"] == "rejected"
        six_trace = client.get(f"/api/v1/requests/{six_body['request']['id']}/trace").json()
        assert six_trace["explanation"] == "BALANCE_INSUFFICIENT"
        assert six_trace["facts"]["annual.first_year_eligible"] is True
        assert six_trace["facts"]["requester.tenure_months"] == 6
        assert six_trace["facts"]["balance.remaining_amount"] == "14"
        assert six_trace["facts"]["balance.shortfall_amount"] == "1"


def test_annual_accrual_rule_is_effective_dated_and_active(seeded: MigratedDb) -> None:
    # The 2028 reform is the inactive AC-15 fixture; activate it only inside this test to
    # prove that the effective date, not the row order, selects the rule.
    with seeded.engine.begin() as connection:
        connection.execute(
            text("UPDATE accrual_rules SET is_active = true WHERE code = 'AR-ANNUAL-2028'")
        )
    with SqlUnitOfWorkFactory(seeded.engine)() as uow:
        absence_type_id = uow.request_read.absence_type_id(ORG_ID, "annual")
        assert absence_type_id is not None
        before_2026 = uow.request_read.annual_accrual_rule(
            ORG_ID, absence_type_id, on_date=date(2025, 12, 31)
        )
        in_2026 = uow.request_read.annual_accrual_rule(
            ORG_ID, absence_type_id, on_date=date(2026, 6, 15)
        )
        in_2028 = uow.request_read.annual_accrual_rule(
            ORG_ID, absence_type_id, on_date=date(2028, 2, 1)
        )

    assert before_2026 is None
    assert in_2026 is not None
    assert in_2026.entitlement_days == 28
    assert in_2026.first_year_months == 6
    assert in_2026.prorate_by_fte is False
    assert in_2028 is not None
    assert in_2028.entitlement_days == 22
