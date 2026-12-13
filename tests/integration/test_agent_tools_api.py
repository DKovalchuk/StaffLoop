"""Agent tool gateway: bearer auth, read-only list_requests, audit and confirm tokens."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from staffloop.application.agent_tools.canonical import preview_digest, sha256_hex
from staffloop.application.agent_tools.confirm_tokens import ConfirmTokenService
from staffloop.application.agent_tools.contracts import (
    ToolContext,
    ToolOutcome,
    ToolPreview,
)
from staffloop.application.ports.identity import ApplicationError
from staffloop.bootstrap.app import create_app
from staffloop.bootstrap.seed import seed_all
from staffloop.bootstrap.seed.personas import ORG_ID, user_id
from staffloop.bootstrap.settings import Settings
from staffloop.core.clock import FixedClock
from staffloop.domain.administration.assignment import AssignmentScope, UserRoleAssignment
from staffloop.domain.administration.role import Role, RoleScopeKind
from staffloop.infrastructure.db.repositories.administration import (
    SqlRoleRepository,
    SqlUserRoleAssignmentRepository,
)
from staffloop.infrastructure.db.uow import SqlUnitOfWorkFactory
from tests.integration.support import MigratedDb

pytestmark = pytest.mark.integration

LOCAL = ZoneInfo("Europe/Chisinau")
DEMO = datetime(2026, 6, 15, 9, 0, tzinfo=LOCAL)
DEMO_UTC = datetime(2026, 6, 15, 6, 0, tzinfo=UTC)
OWNER = 14
EMPLOYEE = 7
MANAGER = 4
ADMIN_ROLE_ID = UUID("2c000000-0000-4000-8000-0000000000b1")


@pytest.fixture
def seeded(migrated_db: MigratedDb) -> MigratedDb:
    seed_all(migrated_db.engine)
    return migrated_db


def grant_agent_administrator(engine: object) -> None:
    with Session(engine) as session, session.begin():  # type: ignore[arg-type]
        SqlRoleRepository(session).add(
            Role.create(
                role_id=ADMIN_ROLE_ID,
                organization_id=ORG_ID,
                code="agent_admin",
                scope_kind=RoleScopeKind.COMPANY,
                rank=90,
                is_system=False,
                permission_codes=frozenset({"admin.agent_token.manage"}),
            )
        )
        SqlUserRoleAssignmentRepository(session).add(
            UserRoleAssignment.grant(
                assignment_id=uuid4(),
                user_id=user_id(OWNER),
                role_id=ADMIN_ROLE_ID,
                scope_type=AssignmentScope.COMPANY,
                valid_from=DEMO_UTC - timedelta(days=1),
                reason="agent tool test administrator",
            )
        )


def agent_client(seeded: MigratedDb) -> TestClient:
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


def issue_token(
    client: TestClient, csrf: str, *, user: int, scopes: list[str], key: str
) -> dict[str, object]:
    response = client.post(
        "/api/v1/admin/agent-tokens",
        json={
            "user_id": str(user_id(user)),
            "name": f"test-{user}",
            "scopes": scopes,
            "ttl_hours": 8,
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert response.status_code == 201, response.text
    return response.json()


def tool_call(
    client: TestClient,
    raw_token: str,
    arguments: dict[str, object],
    *,
    dry_run: bool = False,
    idempotency_key: str | None = None,
    correlation_id: str | None = None,
) -> object:
    headers = {"Authorization": f"Bearer {raw_token}"}
    if idempotency_key:
        headers["Idempotency-Key"] = idempotency_key
    if correlation_id:
        headers["X-Correlation-ID"] = correlation_id
    return client.post(
        "/api/v1/agent/tools/list_requests",
        json={"arguments": arguments, "dry_run": dry_run},
        headers=headers,
    )


def create_leave(client: TestClient, csrf: str, key: str) -> dict[str, object]:
    response = client.post(
        "/api/v1/me/requests",
        json={
            "absence_type": "annual",
            "start_date": "2026-08-17",
            "end_date": "2026-08-20",
            "reason": "agent tool visibility test",
        },
        headers={"X-CSRF-Token": csrf, "Idempotency-Key": key},
    )
    assert response.status_code == 201, response.text
    return response.json()


def audit_row(engine: object, token_id: UUID) -> dict[str, object]:
    with engine.connect() as connection:  # type: ignore[attr-defined]
        return dict(
            connection.execute(
                text(
                    "SELECT actor_type, actor_user_id, agent_token_id, on_behalf_of_user_id, "
                    "correlation_id, action, outcome FROM audit_logs "
                    "WHERE action = 'agent.list_requests' AND agent_token_id = :token "
                    "ORDER BY chain_seq DESC LIMIT 1"
                ),
                {"token": token_id},
            )
            .mappings()
            .one()
        )


def test_list_requests_is_scoped_and_audited(seeded: MigratedDb) -> None:
    grant_agent_administrator(seeded.engine)
    correlation = uuid4()
    with agent_client(seeded) as client:
        owner_csrf = login(client, OWNER)
        employee_token = issue_token(
            client, owner_csrf, user=EMPLOYEE, scopes=["employee"], key="agent-token-emp"
        )
        manager_token = issue_token(
            client, owner_csrf, user=MANAGER, scopes=["employee", "manager"], key="agent-token-mgr"
        )
        employee_csrf = login(client, EMPLOYEE)
        created = create_leave(client, employee_csrf, "agent-list-leave-0001")
        request_id = created["request"]["id"]

        own = tool_call(
            client,
            str(employee_token["token"]),
            {"scope": "self", "page": 1, "page_size": 20},
            correlation_id=str(correlation),
        )
        assert own.status_code == 200, own.text
        body = own.json()
        assert body["status"] == "ok"
        assert body["audit"]["action"] == "agent.list_requests"
        assert body["audit"]["outcome"] == "success"
        assert own.headers["X-Correlation-ID"] == str(correlation)
        assert any(item["request_id"] == request_id for item in body["result"]["items"])
        assert all(
            item["requested_by_user_id"] == str(user_id(EMPLOYEE))
            for item in body["result"]["items"]
        )

        team = tool_call(
            client, str(manager_token["token"]), {"scope": "team", "page": 1, "page_size": 20}
        )
        assert team.status_code == 200, team.text
        assert any(item["request_id"] == request_id for item in team.json()["result"]["items"])

        company = tool_call(
            client, str(employee_token["token"]), {"scope": "company", "page": 1, "page_size": 20}
        )
        assert company.status_code == 403
        assert company.json()["code"] == "forbidden"

        team_denied = tool_call(
            client, str(employee_token["token"]), {"scope": "team", "page": 1, "page_size": 20}
        )
        assert team_denied.status_code == 403

        dry_run = tool_call(
            client,
            str(employee_token["token"]),
            {"scope": "self"},
            dry_run=True,
        )
        assert dry_run.status_code == 422

    row = audit_row(seeded.engine, UUID(str(employee_token["token_view"]["id"])))
    assert row["actor_type"] == "agent"
    assert row["agent_token_id"] == UUID(str(employee_token["token_view"]["id"]))
    assert row["on_behalf_of_user_id"] == user_id(EMPLOYEE)
    assert row["correlation_id"] == correlation
    assert row["outcome"] == "success"


def test_gateway_rejects_missing_unknown_and_revoked_credentials(seeded: MigratedDb) -> None:
    grant_agent_administrator(seeded.engine)
    with agent_client(seeded) as client:
        owner_csrf = login(client, OWNER)
        token = issue_token(
            client, owner_csrf, user=EMPLOYEE, scopes=["employee"], key="agent-token-revoke"
        )
        raw = str(token["token"])

        missing = client.post(
            "/api/v1/agent/tools/list_requests",
            json={"arguments": {"scope": "self"}, "dry_run": False},
        )
        assert missing.status_code == 401
        assert missing.json()["code"] == "authentication_required"

        unknown = client.post(
            "/api/v1/agent/tools/not_a_tool",
            json={"arguments": {}, "dry_run": False},
            headers={"Authorization": f"Bearer {raw}"},
        )
        assert unknown.status_code == 404

        revoked = client.post(
            f"/api/v1/admin/agent-tokens/{token['token_view']['id']}/revoke",
            json={"expected_version": 0, "reason": "test"},
            headers={"X-CSRF-Token": owner_csrf, "Idempotency-Key": "agent-tool-revoke-0001"},
        )
        assert revoked.status_code == 200, revoked.text

        denied = client.post(
            "/api/v1/agent/tools/list_requests",
            json={"arguments": {"scope": "self"}, "dry_run": False},
            headers={"Authorization": f"Bearer {raw}"},
        )
        assert denied.status_code == 401
        assert denied.json()["code"] == "token_revoked"


def test_confirm_token_is_single_use_bound_and_expiring(seeded: MigratedDb) -> None:
    uow_factory = SqlUnitOfWorkFactory(seeded.engine)
    service = ConfirmTokenService(uow_factory, clock=FixedClock(DEMO))
    offer_token_hash = sha256_hex({"offer_token": "synthetic-offer-token"})
    subject = user_id(EMPLOYEE)
    arguments_hash = sha256_hex({"absence_type": "annual"})
    preview_hash = sha256_hex({"route": "auto_approved"})

    issued = service.issue(
        organization_id=ORG_ID,
        tool="propose_leave",
        arguments_hash=arguments_hash,
        preview_hash=preview_hash,
        offer_token_hash=offer_token_hash,
        subject_user_id=subject,
        correlation_id=uuid4(),
    )
    claimed = service.claim(
        raw_token=issued.raw,
        organization_id=ORG_ID,
        tool="propose_leave",
        arguments_hash=arguments_hash,
        preview_hash=preview_hash,
        offer_token_hash=offer_token_hash,
        subject_user_id=subject,
    )
    assert claimed.id == issued.id
    with pytest.raises(ApplicationError) as consumed:
        service.claim(
            raw_token=issued.raw,
            organization_id=ORG_ID,
            tool="propose_leave",
            arguments_hash=arguments_hash,
            preview_hash=preview_hash,
            offer_token_hash=offer_token_hash,
            subject_user_id=subject,
        )
    assert consumed.value.code == "confirm_token_consumed"

    service.release(token_id=claimed.id)
    service.claim(
        raw_token=issued.raw,
        organization_id=ORG_ID,
        tool="propose_leave",
        arguments_hash=arguments_hash,
        preview_hash=preview_hash,
        offer_token_hash=offer_token_hash,
        subject_user_id=subject,
    )

    expired = service.issue(
        organization_id=ORG_ID,
        tool="propose_leave",
        arguments_hash=arguments_hash,
        preview_hash=preview_hash,
        offer_token_hash=offer_token_hash,
        subject_user_id=subject,
    )
    later = FixedClock(DEMO + timedelta(seconds=601))
    with pytest.raises(ApplicationError) as expired_error:
        ConfirmTokenService(uow_factory, clock=later).claim(
            raw_token=expired.raw,
            organization_id=ORG_ID,
            tool="propose_leave",
            arguments_hash=arguments_hash,
            preview_hash=preview_hash,
            offer_token_hash=offer_token_hash,
            subject_user_id=subject,
        )
    assert expired_error.value.code == "confirm_token_expired"

    mismatched = service.issue(
        organization_id=ORG_ID,
        tool="propose_leave",
        arguments_hash=arguments_hash,
        preview_hash=preview_hash,
        offer_token_hash=offer_token_hash,
        subject_user_id=subject,
    )
    with pytest.raises(ApplicationError) as mismatch:
        service.claim(
            raw_token=mismatched.raw,
            organization_id=ORG_ID,
            tool="propose_leave",
            arguments_hash=arguments_hash,
            preview_hash=sha256_hex({"route": "pending_manager"}),
            offer_token_hash=offer_token_hash,
            subject_user_id=subject,
        )
    assert mismatch.value.code == "preview_mismatch"

    wrong_binding = service.issue(
        organization_id=ORG_ID,
        tool="propose_leave",
        arguments_hash=arguments_hash,
        preview_hash=preview_hash,
        offer_token_hash=offer_token_hash,
        subject_user_id=subject,
    )
    with pytest.raises(ApplicationError) as binding:
        service.claim(
            raw_token=wrong_binding.raw,
            organization_id=ORG_ID,
            tool="other_tool",
            arguments_hash=arguments_hash,
            preview_hash=preview_hash,
            offer_token_hash=offer_token_hash,
            subject_user_id=subject,
        )
    assert binding.value.code == "confirm_token_invalid"


def test_get_balance_is_scoped(seeded: MigratedDb) -> None:
    from staffloop.bootstrap.seed.employment import employee_id

    grant_agent_administrator(seeded.engine)
    with agent_client(seeded) as client:
        owner_csrf = login(client, OWNER)
        employee_token = issue_token(
            client, owner_csrf, user=EMPLOYEE, scopes=["employee"], key="agent-balance-emp"
        )
        manager_token = issue_token(
            client,
            owner_csrf,
            user=MANAGER,
            scopes=["employee", "manager"],
            key="agent-balance-mgr",
        )

        own = client.post(
            "/api/v1/agent/tools/get_balance",
            json={"arguments": {"absence_type": "annual"}, "dry_run": False},
            headers={"Authorization": f"Bearer {employee_token['token']}"},
        )
        assert own.status_code == 200, own.text
        body = own.json()["result"]
        assert body["employee_id"] == str(employee_id(EMPLOYEE))
        assert body["policy_id"] == "accrual"
        assert body["balances"]
        assert all(item["absence_type"] == "annual" for item in body["balances"])
        assert body["balances"][0]["available"] >= 0

        other = client.post(
            "/api/v1/agent/tools/get_balance",
            json={
                "arguments": {"employee_id": str(employee_id(5)), "absence_type": "annual"},
                "dry_run": False,
            },
            headers={"Authorization": f"Bearer {employee_token['token']}"},
        )
        assert other.status_code == 403

        team = client.post(
            "/api/v1/agent/tools/get_balance",
            json={
                "arguments": {"employee_id": str(employee_id(5)), "absence_type": "annual"},
                "dry_run": False,
            },
            headers={"Authorization": f"Bearer {manager_token['token']}"},
        )
        assert team.status_code == 200, team.text
        assert team.json()["result"]["employee_id"] == str(employee_id(5))


def test_check_availability_and_alternatives(seeded: MigratedDb) -> None:
    grant_agent_administrator(seeded.engine)
    with agent_client(seeded) as client:
        owner_csrf = login(client, OWNER)
        token = issue_token(
            client, owner_csrf, user=EMPLOYEE, scopes=["employee"], key="agent-availability"
        )
        headers = {"Authorization": f"Bearer {token['token']}"}

        availability = client.post(
            "/api/v1/agent/tools/check_availability",
            json={
                "arguments": {
                    "date_range": {"start_date": "2026-08-17", "end_date": "2026-08-20"},
                    "absence_type": "annual",
                },
                "dry_run": False,
            },
            headers=headers,
        )
        assert availability.status_code == 200, availability.text
        result = availability.json()["result"]
        assert result["date_range"] == {"start_date": "2026-08-17", "end_date": "2026-08-20"}
        assert result["timezone"] == "Europe/Chisinau"
        assert result["calendar_days"] == 4
        assert result["working_days"] >= 1
        assert result["coverage"]["status"] in {"covered", "at_risk", "uncovered"}
        assert result["policy_id"] == "leave_approval"
        assert result["policy_version"] == 1

        alternatives = client.post(
            "/api/v1/agent/tools/suggest_alternatives",
            json={
                "arguments": {
                    "absence_type": "annual",
                    "date_range": {"start_date": "2026-08-17", "end_date": "2026-08-20"},
                    "limit": 3,
                },
                "dry_run": False,
            },
            headers=headers,
        )
        assert alternatives.status_code == 200, alternatives.text
        body = alternatives.json()["result"]
        assert body["requested_range"] == {
            "start_date": "2026-08-17",
            "end_date": "2026-08-20",
        }
        assert body["deterministic"] is True
        assert len(body["alternatives"]) <= 3
        for item in body["alternatives"]:
            assert 1 <= item["rank"] <= 3
            assert item["coverage_status"] in {"covered", "at_risk", "uncovered"}
            assert item["days"] >= 0


def _count(engine: object, table: str) -> int:
    with engine.connect() as connection:  # type: ignore[attr-defined]
        return int(connection.execute(text(f"SELECT count(*) FROM {table}")).scalar_one())


def test_propose_leave_two_phase_replay_and_stale_preview(seeded: MigratedDb) -> None:
    grant_agent_administrator(seeded.engine)
    with agent_client(seeded) as client:
        owner_csrf = login(client, OWNER)
        token = issue_token(
            client, owner_csrf, user=EMPLOYEE, scopes=["employee"], key="agent-leave-token"
        )
        headers = {"Authorization": f"Bearer {token['token']}"}
        arguments = {
            "absence_type": "annual",
            "start_date": "2026-09-07",
            "end_date": "2026-09-09",
            "reason": "agent two-phase test",
        }
        before = _count(seeded.engine, "requests")

        dry = client.post(
            "/api/v1/agent/tools/propose_leave",
            json={"arguments": arguments, "dry_run": True},
            headers=headers,
        )
        assert dry.status_code == 200, dry.text
        preview = dry.json()
        assert preview["status"] == "preview"
        assert preview["preview"]["route"] in {"auto_approved", "pending_manager"}
        assert preview["trace"]["facts_hash"]
        assert _count(seeded.engine, "requests") == before

        confirm = client.post(
            "/api/v1/agent/tools/propose_leave",
            json={
                "arguments": arguments,
                "dry_run": False,
                "confirm_token": preview["confirm_token"],
                "preview_hash": preview["preview_hash"],
            },
            headers={**headers, "Idempotency-Key": "agent-leave-confirm-0001"},
        )
        assert confirm.status_code == 200, confirm.text
        applied = confirm.json()
        assert applied["status"] == "applied"
        assert applied["idempotency"]["replayed"] is False
        assert applied["result"]["request_id"]
        assert _count(seeded.engine, "requests") == before + 1

        replay = client.post(
            "/api/v1/agent/tools/propose_leave",
            json={
                "arguments": arguments,
                "dry_run": False,
                "confirm_token": preview["confirm_token"],
                "preview_hash": preview["preview_hash"],
            },
            headers={**headers, "Idempotency-Key": "agent-leave-confirm-0001"},
        )
        assert replay.status_code == 200, replay.text
        assert replay.json()["idempotency"]["replayed"] is True
        assert replay.json()["result"]["request_id"] == applied["result"]["request_id"]
        assert _count(seeded.engine, "requests") == before + 1

        other_key = client.post(
            "/api/v1/agent/tools/propose_leave",
            json={
                "arguments": arguments,
                "dry_run": False,
                "confirm_token": preview["confirm_token"],
                "preview_hash": preview["preview_hash"],
            },
            headers={**headers, "Idempotency-Key": "agent-leave-confirm-0002"},
        )
        assert other_key.status_code == 409
        assert other_key.json()["code"] == "confirm_token_consumed"
        assert _count(seeded.engine, "requests") == before + 1

        stale_token = issue_token(
            client, owner_csrf, user=13, scopes=["employee"], key="agent-leave-stale-token"
        )
        stale_headers = {"Authorization": f"Bearer {stale_token['token']}"}
        with seeded.engine.connect() as connection:
            connection.execute(
                text(
                    "UPDATE leave_balances SET entitlement_days = entitlement_days + 10, "
                    "version = version + 1 WHERE employee_id = "
                    "(SELECT id FROM employees WHERE person_id = "
                    "(SELECT person_id FROM users WHERE id = :user)) "
                    "AND absence_type_id = (SELECT id FROM absence_types WHERE code = 'annual')"
                ),
                {"user": user_id(13)},
            )
            connection.commit()
        stale_dry = client.post(
            "/api/v1/agent/tools/propose_leave",
            json={
                "arguments": {
                    "absence_type": "annual",
                    "start_date": "2026-11-09",
                    "end_date": "2026-11-10",
                    "reason": "stale preview test",
                },
                "dry_run": True,
            },
            headers=stale_headers,
        )
        assert stale_dry.status_code == 200, stale_dry.text
        stale = stale_dry.json()
        assert stale["preview"]["route"] in {"auto_approved", "pending_manager"}
        with seeded.engine.connect() as connection:
            connection.execute(
                text(
                    "UPDATE leave_balances SET used_days = used_days + 1, version = version + 1 "
                    "WHERE employee_id = (SELECT id FROM employees WHERE person_id = "
                    "(SELECT person_id FROM users WHERE id = :user)) "
                    "AND absence_type_id = (SELECT id FROM absence_types WHERE code = 'annual')"
                ),
                {"user": user_id(13)},
            )
            connection.commit()
        stale_confirm = client.post(
            "/api/v1/agent/tools/propose_leave",
            json={
                "arguments": {
                    "absence_type": "annual",
                    "start_date": "2026-11-09",
                    "end_date": "2026-11-10",
                    "reason": "stale preview test",
                },
                "dry_run": False,
                "confirm_token": stale["confirm_token"],
                "preview_hash": stale["preview_hash"],
            },
            headers={**stale_headers, "Idempotency-Key": "agent-leave-confirm-0003"},
        )
        assert stale_confirm.status_code == 409, stale_confirm.text
        assert stale_confirm.json()["code"] == "preview_stale"
        assert _count(seeded.engine, "requests") == before + 1


def test_report_sick_two_phase(seeded: MigratedDb) -> None:
    grant_agent_administrator(seeded.engine)
    with agent_client(seeded) as client:
        owner_csrf = login(client, OWNER)
        token = issue_token(
            client, owner_csrf, user=EMPLOYEE, scopes=["employee"], key="agent-sick-token"
        )
        headers = {"Authorization": f"Bearer {token['token']}"}
        arguments = {
            "start_date": "2026-09-14",
            "end_date": "2026-09-18",
            "medical_certificate": {
                "number": "CM-2026-0001",
                "issued_on": "2026-09-14",
                "issued_by": "Synthetic Clinic",
            },
            "note": "synthetic sick record",
        }
        before_requests = _count(seeded.engine, "requests")
        before_absences = _count(seeded.engine, "absences")

        dry = client.post(
            "/api/v1/agent/tools/report_sick",
            json={"arguments": arguments, "dry_run": True},
            headers=headers,
        )
        assert dry.status_code == 200, dry.text
        preview = dry.json()
        assert preview["preview"]["status"] == "recorded"
        assert preview["preview"]["split"]["employer_paid_days"] == 5
        assert preview["preview"]["split"]["cnas_paid_days"] == 0
        assert _count(seeded.engine, "requests") == before_requests

        confirm = client.post(
            "/api/v1/agent/tools/report_sick",
            json={
                "arguments": arguments,
                "dry_run": False,
                "confirm_token": preview["confirm_token"],
                "preview_hash": preview["preview_hash"],
            },
            headers={**headers, "Idempotency-Key": "agent-sick-confirm-0001"},
        )
        assert confirm.status_code == 200, confirm.text
        applied = confirm.json()
        assert applied["status"] == "applied"
        assert applied["result"]["status"] == "recorded"
        assert applied["result"]["absence_id"]
        assert _count(seeded.engine, "requests") == before_requests + 1
        assert _count(seeded.engine, "absences") == before_absences + 1

        replay = client.post(
            "/api/v1/agent/tools/report_sick",
            json={
                "arguments": arguments,
                "dry_run": False,
                "confirm_token": preview["confirm_token"],
                "preview_hash": preview["preview_hash"],
            },
            headers={**headers, "Idempotency-Key": "agent-sick-confirm-0001"},
        )
        assert replay.status_code == 200, replay.text
        assert replay.json()["idempotency"]["replayed"] is True
        assert replay.json()["result"]["absence_id"] == applied["result"]["absence_id"]


def test_decide_request_two_phase(seeded: MigratedDb) -> None:
    grant_agent_administrator(seeded.engine)
    request_id = UUID("14000000-0000-4000-8000-000000000002")
    with agent_client(seeded) as client:
        owner_csrf = login(client, OWNER)
        token = issue_token(
            client,
            owner_csrf,
            user=MANAGER,
            scopes=["employee", "manager"],
            key="agent-decide-token",
        )
        headers = {"Authorization": f"Bearer {token['token']}"}
        arguments = {
            "request_id": str(request_id),
            "decision": "approve",
            "comment": "coverage confirmed",
            "expected_version": 0,
        }

        dry = client.post(
            "/api/v1/agent/tools/decide_request",
            json={"arguments": arguments, "dry_run": True},
            headers=headers,
        )
        assert dry.status_code == 200, dry.text
        preview = dry.json()
        assert preview["preview"]["current_status"] == "pending_manager"
        assert preview["preview"]["next_status"] == "materialized"

        confirm = client.post(
            "/api/v1/agent/tools/decide_request",
            json={
                "arguments": arguments,
                "dry_run": False,
                "confirm_token": preview["confirm_token"],
                "preview_hash": preview["preview_hash"],
            },
            headers={**headers, "Idempotency-Key": "agent-decide-confirm-0001"},
        )
        assert confirm.status_code == 200, confirm.text
        applied = confirm.json()
        assert applied["result"]["status"] == "materialized"
        assert applied["result"]["approval_status"] == "approved"

        replay = client.post(
            "/api/v1/agent/tools/decide_request",
            json={
                "arguments": arguments,
                "dry_run": False,
                "confirm_token": preview["confirm_token"],
                "preview_hash": preview["preview_hash"],
            },
            headers={**headers, "Idempotency-Key": "agent-decide-confirm-0001"},
        )
        assert replay.status_code == 200, replay.text
        assert replay.json()["idempotency"]["replayed"] is True
        assert replay.json()["result"]["request_id"] == applied["result"]["request_id"]


class _EchoTool:
    """Test-only mutating tool that exercises the generic two-phase gateway."""

    name = "test_echo"
    version = "1.0"
    two_phase = True
    scope_groups = (frozenset({"employee"}),)
    rate_limit = (30, 60)

    def validate(self, arguments: object) -> dict[str, object]:
        if not isinstance(arguments, dict):
            raise ApplicationError("validation_failed", status=422)
        return dict(arguments)

    def preview(self, context: ToolContext, arguments: dict[str, object]) -> ToolPreview:
        preview = {
            "value": arguments.get("value"),
            "employee": str(context.principal.profile.user_id),
        }
        return ToolPreview(preview=preview, preview_hash=preview_digest(preview=preview))

    def execute(self, context: ToolContext, arguments: dict[str, object]) -> ToolOutcome:
        return ToolOutcome(result={"value": arguments.get("value")})

    def read(self, context: ToolContext, arguments: object) -> ToolOutcome:
        raise ApplicationError("state_conflict", status=409)


def test_generic_two_phase_protocol_replay_and_consumption(seeded: MigratedDb) -> None:
    grant_agent_administrator(seeded.engine)
    with agent_client(seeded) as client:
        owner_csrf = login(client, OWNER)
        token = issue_token(
            client, owner_csrf, user=EMPLOYEE, scopes=["employee"], key="agent-echo-token"
        )
        client.app.state.agent_tools.register(_EchoTool())
        headers = {"Authorization": f"Bearer {token['token']}"}
        arguments = {"value": "hello"}
        dry = client.post(
            "/api/v1/agent/tools/test_echo",
            json={"arguments": arguments, "dry_run": True},
            headers=headers,
        )
        assert dry.status_code == 200, dry.text
        preview = dry.json()
        assert preview["status"] == "preview"
        confirm = client.post(
            "/api/v1/agent/tools/test_echo",
            json={
                "arguments": arguments,
                "dry_run": False,
                "confirm_token": preview["confirm_token"],
                "preview_hash": preview["preview_hash"],
            },
            headers={**headers, "Idempotency-Key": "agent-echo-confirm-0001"},
        )
        assert confirm.status_code == 200, confirm.text
        assert confirm.json()["idempotency"]["replayed"] is False
        consumed = client.post(
            "/api/v1/agent/tools/test_echo",
            json={
                "arguments": arguments,
                "dry_run": False,
                "confirm_token": preview["confirm_token"],
                "preview_hash": preview["preview_hash"],
            },
            headers={**headers, "Idempotency-Key": "agent-echo-confirm-0002"},
        )
        assert consumed.status_code == 409
        assert consumed.json()["code"] == "confirm_token_consumed"


def test_preview_and_confirm_share_correlation_with_distinct_agent_calls(
    seeded: MigratedDb,
) -> None:
    grant_agent_administrator(seeded.engine)
    correlation_id = uuid4()
    with agent_client(seeded) as client:
        owner_csrf = login(client, OWNER)
        token = issue_token(
            client, owner_csrf, user=EMPLOYEE, scopes=["employee"], key="agent-correlation-token"
        )
        token_id = UUID(str(token["token_view"]["id"]))
        headers = {"Authorization": f"Bearer {token['token']}"}
        arguments = {
            "absence_type": "annual",
            "start_date": "2026-09-07",
            "end_date": "2026-09-09",
            "reason": "agent correlation test",
        }
        dry = client.post(
            "/api/v1/agent/tools/propose_leave",
            json={"arguments": arguments, "dry_run": True},
            headers={
                **headers,
                "X-Request-ID": "agent-preview-request-0001",
                "X-Correlation-ID": str(correlation_id),
            },
        )
        assert dry.status_code == 200, dry.text
        preview = dry.json()
        confirm = client.post(
            "/api/v1/agent/tools/propose_leave",
            json={
                "arguments": arguments,
                "dry_run": False,
                "confirm_token": preview["confirm_token"],
                "preview_hash": preview["preview_hash"],
            },
            headers={**headers, "Idempotency-Key": "agent-correlation-confirm-0001"},
        )
        assert confirm.status_code == 200, confirm.text
        replay = client.post(
            "/api/v1/agent/tools/propose_leave",
            json={
                "arguments": arguments,
                "dry_run": False,
                "confirm_token": preview["confirm_token"],
                "preview_hash": preview["preview_hash"],
            },
            headers={**headers, "Idempotency-Key": "agent-correlation-confirm-0001"},
        )
        assert replay.status_code == 200, replay.text
        consumed = client.post(
            "/api/v1/agent/tools/propose_leave",
            json={
                "arguments": arguments,
                "dry_run": False,
                "confirm_token": preview["confirm_token"],
                "preview_hash": preview["preview_hash"],
            },
            headers={**headers, "Idempotency-Key": "agent-correlation-confirm-0002"},
        )
        assert consumed.status_code == 409
        assert consumed.json()["code"] == "confirm_token_consumed"

    with seeded.engine.connect() as connection:
        rows = (
            connection.execute(
                text(
                    "SELECT action, correlation_id, error_code, after_state FROM audit_logs "
                    "WHERE agent_token_id = :token AND action LIKE 'agent.propose_leave.%' "
                    "ORDER BY chain_seq"
                ),
                {"token": token_id},
            )
            .mappings()
            .all()
        )
    assert len(rows) == 4
    assert {row["correlation_id"] for row in rows} == {correlation_id}
    assert {row["action"] for row in rows} == {
        "agent.propose_leave.preview",
        "agent.propose_leave.confirm",
    }
    call_ids = {row["after_state"]["agent_call_id"] for row in rows}
    assert len(call_ids) == 4
    assert all(UUID(call_id) for call_id in call_ids)
    assert all(row["after_state"]["tool"] == "propose_leave" for row in rows)
    assert next(row for row in rows if row["error_code"])["error_code"] == (
        "confirm_token_consumed"
    )


def test_expired_confirm_audit_keeps_the_preview_correlation(
    seeded: MigratedDb,
) -> None:
    grant_agent_administrator(seeded.engine)
    correlation_id = uuid4()
    with agent_client(seeded) as client:
        owner_csrf = login(client, OWNER)
        token = issue_token(
            client, owner_csrf, user=EMPLOYEE, scopes=["employee"], key="agent-expired-token"
        )
        token_id = UUID(str(token["token_view"]["id"]))
        arguments = {
            "absence_type": "annual",
            "start_date": "2026-09-07",
            "end_date": "2026-09-09",
            "reason": "expired confirmation test",
        }
        preview_hash = sha256_hex({"preview": "expired"})
        issued = ConfirmTokenService(
            SqlUnitOfWorkFactory(seeded.engine),
            clock=FixedClock(DEMO - timedelta(seconds=601)),
        ).issue(
            organization_id=ORG_ID,
            tool="propose_leave",
            arguments_hash=sha256_hex(arguments),
            preview_hash=preview_hash,
            agent_token_id=token_id,
            subject_user_id=user_id(EMPLOYEE),
            correlation_id=correlation_id,
        )
        response = client.post(
            "/api/v1/agent/tools/propose_leave",
            json={
                "arguments": arguments,
                "dry_run": False,
                "confirm_token": issued.raw,
                "preview_hash": f"sha256:{preview_hash}",
            },
            headers={
                "Authorization": f"Bearer {token['token']}",
                "Idempotency-Key": "agent-expired-confirm-0001",
            },
        )
        assert response.status_code == 410
        assert response.json()["code"] == "confirm_token_expired"

    with seeded.engine.connect() as connection:
        row = (
            connection.execute(
                text(
                    "SELECT correlation_id, error_code, after_state FROM audit_logs "
                    "WHERE agent_token_id = :token "
                    "AND action = 'agent.propose_leave.confirm' ORDER BY chain_seq DESC LIMIT 1"
                ),
                {"token": token_id},
            )
            .mappings()
            .one()
        )
    assert row["correlation_id"] == correlation_id
    assert row["error_code"] == "confirm_token_expired"
    assert UUID(row["after_state"]["agent_call_id"])
