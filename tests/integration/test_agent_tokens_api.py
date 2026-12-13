"""Agent token admin API and bearer authentication (T11a)."""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from staffloop.application.identity.agent_tokens import AuthenticateAgentToken
from staffloop.application.identity.authenticate import DisableUser
from staffloop.application.ports.identity import AuthenticationFailed
from staffloop.bootstrap.app import create_app
from staffloop.bootstrap.seed import seed_all
from staffloop.bootstrap.seed.personas import ORG_ID, user_id
from staffloop.bootstrap.settings import Settings
from staffloop.core.clock import FixedClock
from staffloop.domain.administration.assignment import AssignmentScope, UserRoleAssignment
from staffloop.domain.administration.role import Role, RoleScopeKind
from staffloop.domain.identity_access.agent_token import parse_agent_token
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
HR = 2
EMPLOYEE = 7
MANAGER = 4
ADMIN_ROLE_ID = UUID("2c000000-0000-4000-8000-0000000000a1")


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
                reason="agent token test administrator",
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


def headers(csrf: str, key: str = "agent-token-admin-0001") -> dict[str, str]:
    return {"X-CSRF-Token": csrf, "Idempotency-Key": key}


def issue_payload(
    *, user: int = EMPLOYEE, scopes: list[str] | None = None, ttl_hours: int = 8
) -> dict[str, object]:
    return {
        "user_id": str(user_id(user)),
        "name": "demo-agent",
        "scopes": scopes or ["employee"],
        "ttl_hours": ttl_hours,
    }


def token_count(engine: object, where: str = "true") -> int:
    with engine.connect() as connection:  # type: ignore[attr-defined]
        return int(
            connection.execute(
                text(f"SELECT count(*) FROM agent_tokens WHERE {where}")
            ).scalar_one()
        )


def audit_actions(engine: object) -> list[str]:
    with engine.connect() as connection:  # type: ignore[attr-defined]
        return list(
            connection.execute(
                text(
                    "SELECT action FROM audit_logs "
                    "WHERE action LIKE 'agent_token.%' ORDER BY chain_seq"
                )
            ).scalars()
        )


def test_issue_list_revoke_and_authenticate(seeded: MigratedDb) -> None:
    grant_agent_administrator(seeded.engine)
    uow_factory = SqlUnitOfWorkFactory(seeded.engine)

    with agent_client(seeded) as client:
        csrf = login(client, OWNER)

        created = client.post(
            "/api/v1/admin/agent-tokens", json=issue_payload(), headers=headers(csrf)
        )
        assert created.status_code == 201, created.text
        body = created.json()
        raw = body["token"]
        token_id, secret = parse_agent_token(raw)
        assert body["token_type"] == "Bearer"
        assert body["token_view"]["scopes"] == ["employee"]
        assert body["token_view"]["status"] == "active"
        assert token_count(seeded.engine) == 1

        with seeded.engine.connect() as connection:
            stored = connection.execute(
                text("SELECT token_hash, token_prefix FROM agent_tokens WHERE id = :id"),
                {"id": token_id},
            ).one()
        assert stored.token_hash == hashlib.sha256(secret.encode("utf-8")).hexdigest()
        assert stored.token_hash != raw
        assert stored.token_prefix == f"sl_agent_{token_id}"

        listing = client.get(
            "/api/v1/admin/agent-tokens", params={"user_id": str(user_id(EMPLOYEE))}
        )
        assert listing.status_code == 200, listing.text
        assert [item["id"] for item in listing.json()["items"]] == [str(token_id)]

        principal = AuthenticateAgentToken(uow_factory, clock=FixedClock(DEMO)).execute(
            raw_token=raw, request_id="agent-auth-test-0001"
        )
        assert principal.profile.user_id == user_id(EMPLOYEE)
        assert principal.token.id == token_id
        assert principal.profile.grant().scopes == frozenset({"employee"})

        revoked = client.post(
            f"/api/v1/admin/agent-tokens/{token_id}/revoke",
            json={"expected_version": 0, "reason": "test cleanup"},
            headers=headers(csrf, "agent-token-revoke-0001"),
        )
        assert revoked.status_code == 200, revoked.text
        assert revoked.json()["status"] == "revoked"

        replay = client.post(
            f"/api/v1/admin/agent-tokens/{token_id}/revoke",
            json={"expected_version": 0, "reason": "test cleanup"},
            headers=headers(csrf, "agent-token-revoke-0001"),
        )
        assert replay.status_code == 200, replay.text
        assert replay.headers.get("Idempotency-Replayed") == "true"

        with pytest.raises(AuthenticationFailed) as revoked_error:
            AuthenticateAgentToken(uow_factory, clock=FixedClock(DEMO)).execute(
                raw_token=raw, request_id="agent-auth-test-0002"
            )
        assert revoked_error.value.code == "token_revoked"

    assert audit_actions(seeded.engine) == ["agent_token.issue", "agent_token.revoke"]
    with seeded.engine.connect() as connection:
        issue_state = connection.execute(
            text("SELECT after_state FROM audit_logs WHERE action = 'agent_token.issue'")
        ).scalar_one()
    assert raw not in str(issue_state)
    assert "token_prefix" in issue_state


def test_issue_requires_the_admin_permission(seeded: MigratedDb) -> None:
    with agent_client(seeded) as client:
        csrf = login(client, EMPLOYEE)
        denied = client.post(
            "/api/v1/admin/agent-tokens", json=issue_payload(), headers=headers(csrf)
        )
        assert denied.status_code == 403
        assert denied.json()["code"] == "forbidden"
        assert token_count(seeded.engine) == 0


def test_issue_rejects_a_disabled_user_and_invalid_input(seeded: MigratedDb) -> None:
    grant_agent_administrator(seeded.engine)
    with agent_client(seeded) as client:
        csrf = login(client, OWNER)

        disabled = client.post(
            "/api/v1/admin/agent-tokens",
            json=issue_payload(user=HR),
            headers=headers(csrf, "agent-token-admin-0002"),
        )
        assert disabled.status_code == 403
        assert disabled.json()["code"] == "user_disabled"

        unknown_scope = client.post(
            "/api/v1/admin/agent-tokens",
            json=issue_payload(scopes=["root"]),
            headers=headers(csrf, "agent-token-admin-0003"),
        )
        assert unknown_scope.status_code == 422

        long_ttl = client.post(
            "/api/v1/admin/agent-tokens",
            json=issue_payload(ttl_hours=25),
            headers=headers(csrf, "agent-token-admin-0004"),
        )
        assert long_ttl.status_code == 422
        assert token_count(seeded.engine) == 0


def test_token_scopes_never_exceed_the_actor(seeded: MigratedDb) -> None:
    grant_agent_administrator(seeded.engine)
    uow_factory = SqlUnitOfWorkFactory(seeded.engine)
    with agent_client(seeded) as client:
        csrf = login(client, OWNER)
        created = client.post(
            "/api/v1/admin/agent-tokens",
            json=issue_payload(user=MANAGER, scopes=["employee", "manager"]),
            headers=headers(csrf, "agent-token-admin-0005"),
        )
        assert created.status_code == 201, created.text

        narrower = client.post(
            "/api/v1/admin/agent-tokens",
            json=issue_payload(user=MANAGER, scopes=["employee"]),
            headers=headers(csrf, "agent-token-admin-0006"),
        )
        assert narrower.status_code == 201, narrower.text

    wide = AuthenticateAgentToken(uow_factory, clock=FixedClock(DEMO)).execute(
        raw_token=created.json()["token"], request_id="agent-auth-test-0003"
    )
    limited = AuthenticateAgentToken(uow_factory, clock=FixedClock(DEMO)).execute(
        raw_token=narrower.json()["token"], request_id="agent-auth-test-0004"
    )
    assert wide.profile.grant().scopes == frozenset({"employee", "manager"})
    assert limited.profile.grant().scopes == frozenset({"employee"})


def test_disabling_a_user_revokes_active_tokens(seeded: MigratedDb) -> None:
    grant_agent_administrator(seeded.engine)
    uow_factory = SqlUnitOfWorkFactory(seeded.engine)
    with agent_client(seeded) as client:
        csrf = login(client, OWNER)
        created = client.post(
            "/api/v1/admin/agent-tokens",
            json=issue_payload(),
            headers=headers(csrf, "agent-token-admin-0007"),
        )
        assert created.status_code == 201, created.text
        raw = created.json()["token"]

    DisableUser(uow_factory).execute(
        user_id=user_id(EMPLOYEE),
        actor_user_id=user_id(OWNER),
        reason="test disable",
        now=DEMO_UTC + timedelta(days=1),
        request_id="agent-disable-test-0001",
    )

    with seeded.engine.connect() as connection:
        status = connection.execute(
            text(
                "SELECT status FROM agent_tokens WHERE user_id = :user",
            ),
            {"user": user_id(EMPLOYEE)},
        ).scalar_one()
    assert status == "revoked"

    with pytest.raises(AuthenticationFailed) as error:
        AuthenticateAgentToken(uow_factory, clock=FixedClock(DEMO)).execute(
            raw_token=raw, request_id="agent-auth-test-0005"
        )
    assert error.value.code in {"token_revoked", "user_disabled"}
