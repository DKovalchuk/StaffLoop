"""Administration API: role matrix, scoped assignments, labels, authorization and audit."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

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
from tests.integration.support import MigratedDb

pytestmark = pytest.mark.integration

DEMO = datetime(2026, 6, 15, 9, 0, tzinfo=ZoneInfo("Europe/Chisinau"))
DEMO_UTC = datetime(2026, 6, 15, 6, 0, tzinfo=UTC)
EMPLOYEE = 3
OWNER = 14
ADMIN_ROLE_ID = UUID("2c000000-0000-4000-8000-000000000099")
ADMIN_PERMISSIONS = frozenset(
    {"admin.role.manage", "admin.assignment.manage", "admin.reference.manage"}
)


@pytest.fixture
def seeded(migrated_db: MigratedDb) -> MigratedDb:
    seed_all(migrated_db.engine)
    return migrated_db


def grant_administrator(engine: object) -> None:
    with Session(engine) as session, session.begin():  # type: ignore[arg-type]
        SqlRoleRepository(session).add(
            Role.create(
                role_id=ADMIN_ROLE_ID,
                organization_id=ORG_ID,
                code="admin",
                scope_kind=RoleScopeKind.COMPANY,
                rank=90,
                is_system=False,
                permission_codes=ADMIN_PERMISSIONS,
            )
        )
        SqlUserRoleAssignmentRepository(session).add(
            UserRoleAssignment.grant(
                assignment_id=uuid4(),
                user_id=user_id(OWNER),
                role_id=ADMIN_ROLE_ID,
                scope_type=AssignmentScope.COMPANY,
                valid_from=DEMO_UTC - timedelta(days=1),
                reason="test administrator",
            )
        )


def administrator_client(seeded: MigratedDb) -> TestClient:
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


def login(client: TestClient, index: int) -> tuple[str, str]:
    response = client.post(
        "/api/v1/auth/login", json={"mode": "demo", "user_id": str(user_id(index))}
    )
    assert response.status_code == 200, response.text
    return response.json()["csrf_token"], response.cookies["sl_session"]


def headers(csrf: str, key: str = "admin-mutation-0001") -> dict[str, str]:
    return {"X-CSRF-Token": csrf, "Idempotency-Key": key}


def test_admin_role_matrix_read_and_update(seeded: MigratedDb) -> None:
    grant_administrator(seeded.engine)
    with administrator_client(seeded) as client:
        csrf, _ = login(client, OWNER)
        listing = client.get("/api/v1/admin/roles")
        assert listing.status_code == 200, listing.text
        me = client.get("/api/v1/me")
        assert me.status_code == 200, me.text
        assert me.json()["user"]["role"] == "admin"
        roles = {item["code"]: item for item in listing.json()["items"]}
        assert {"employee", "manager", "director", "hr", "accountant", "owner"} <= set(roles)
        hr = roles["hr"]
        requested = sorted(set(hr["permissions"]) | {"admin.calendar.manage"})

        updated = client.put(
            "/api/v1/admin/roles/hr/permissions",
            json={"permission_codes": requested, "expected_version": hr["version"]},
            headers=headers(csrf),
        )
        assert updated.status_code == 200, updated.text
        assert updated.json()["permissions"] == requested
        assert updated.json()["version"] > hr["version"]

        stale = client.put(
            "/api/v1/admin/roles/hr/permissions",
            json={"permission_codes": requested, "expected_version": hr["version"]},
            headers=headers(csrf, "admin-mutation-0002"),
        )
        assert stale.status_code == 409
        assert stale.json()["code"] == "version_mismatch"


def test_admin_mutations_require_csrf_and_idempotency_key(seeded: MigratedDb) -> None:
    grant_administrator(seeded.engine)
    with administrator_client(seeded) as client:
        csrf, _ = login(client, OWNER)
        no_csrf = client.put(
            "/api/v1/admin/roles/hr/permissions",
            json={"permission_codes": [], "expected_version": 0},
            headers={"Idempotency-Key": "admin-mutation-0003"},
        )
        assert no_csrf.status_code == 403
        assert no_csrf.json()["code"] == "csrf_failed"

        no_key = client.put(
            "/api/v1/admin/roles/hr/permissions",
            json={"permission_codes": [], "expected_version": 0},
            headers={"X-CSRF-Token": csrf},
        )
        assert no_key.status_code == 400
        assert no_key.json()["code"] == "invalid_idempotency_key"


def test_non_admin_is_denied_and_the_denial_is_audited(seeded: MigratedDb) -> None:
    grant_administrator(seeded.engine)
    with administrator_client(seeded) as client:
        login(client, EMPLOYEE)
        denied = client.get("/api/v1/admin/roles", headers={"X-Request-ID": "review-request-0001"})
    assert denied.status_code == 403
    assert denied.json()["code"] == "forbidden"

    with seeded.engine.connect() as connection:  # type: ignore[attr-defined]
        row = connection.execute(
            text(
                "SELECT actor_role, outcome, error_code, request_id FROM audit_logs "
                "WHERE action = 'admin.authorize' ORDER BY chain_seq DESC LIMIT 1"
            )
        ).one()
    assert row.actor_role == "employee"
    assert row.outcome == "denied"
    assert row.error_code == "forbidden"
    assert row.request_id == "review-request-0001"


def test_assignment_grant_list_and_revoke(seeded: MigratedDb) -> None:
    grant_administrator(seeded.engine)
    with administrator_client(seeded) as client:
        csrf, _ = login(client, OWNER)
        created = client.post(
            "/api/v1/admin/assignments",
            json={
                "user_id": str(user_id(EMPLOYEE)),
                "role_code": "manager",
                "scope_type": "org_unit",
                "scope_id": "02000000-0000-4000-8000-000000000003",
                "valid_from": (DEMO_UTC - timedelta(days=1)).isoformat(),
                "reason": "acting manager",
            },
            headers=headers(csrf, "admin-assignment-0001"),
        )
        assert created.status_code == 201, created.text
        assignment = created.json()
        assert assignment["role_code"] == "manager"
        assert assignment["is_active"] is True

        listing = client.get(f"/api/v1/admin/assignments?user_id={user_id(EMPLOYEE)}")
        assert listing.status_code == 200, listing.text
        assert any(item["id"] == assignment["id"] for item in listing.json()["items"])

        revoked = client.post(
            f"/api/v1/admin/assignments/{assignment['id']}/revoke",
            json={"expected_version": assignment["version"]},
            headers=headers(csrf, "admin-assignment-0002"),
        )
        assert revoked.status_code == 200, revoked.text
        assert revoked.json()["is_active"] is False

        stale = client.post(
            f"/api/v1/admin/assignments/{assignment['id']}/revoke",
            json={"expected_version": assignment["version"]},
            headers=headers(csrf, "admin-assignment-0003"),
        )
        assert stale.status_code == 409
        assert stale.json()["code"] == "version_mismatch"


def test_reference_label_update_is_persisted_and_audited(seeded: MigratedDb) -> None:
    grant_administrator(seeded.engine)
    with administrator_client(seeded) as client:
        csrf, _ = login(client, OWNER)
        before = client.get("/api/v1/admin/reference-labels?namespace=role")
        assert before.status_code == 200, before.text
        updated = client.put(
            "/api/v1/admin/reference-labels/role/manager/ru",
            json={"label": "Руководитель (test)"},
            headers=headers(csrf, "admin-label-0001"),
        )
        assert updated.status_code == 200, updated.text
        assert updated.json()["label"] == "Руководитель (test)"

    with seeded.engine.connect() as connection:  # type: ignore[attr-defined]
        label = connection.execute(
            text(
                "SELECT label FROM reference_labels "
                "WHERE namespace_code = 'role' AND item_code = 'manager' AND locale_code = 'ru'"
            )
        ).scalar_one()
        audit = connection.execute(
            text(
                "SELECT action, outcome, actor_role FROM audit_logs "
                "WHERE action = 'reference.label.update' ORDER BY chain_seq DESC LIMIT 1"
            )
        ).one()
        event = connection.execute(
            text("SELECT count(*) FROM events WHERE event_type = 'reference.updated'")
        ).scalar_one()
    assert label == "Руководитель (test)"
    assert (audit.action, audit.outcome, audit.actor_role) == (
        "reference.label.update",
        "success",
        "admin",
    )
    assert event == 1


def test_admin_routes_require_an_authenticated_session(seeded: MigratedDb) -> None:
    grant_administrator(seeded.engine)
    with administrator_client(seeded) as client:
        response = client.get("/api/v1/admin/roles")
    assert response.status_code == 401
    assert response.json()["code"] == "authentication_required"


def test_identical_assignment_grant_is_replay_safe(seeded: MigratedDb) -> None:
    grant_administrator(seeded.engine)
    payload = {
        "user_id": str(user_id(EMPLOYEE)),
        "role_code": "manager",
        "scope_type": "org_unit",
        "scope_id": "02000000-0000-4000-8000-000000000003",
        "valid_from": (DEMO_UTC - timedelta(days=1)).isoformat(),
        "reason": "acting manager",
    }
    with administrator_client(seeded) as client:
        csrf, _ = login(client, OWNER)
        first = client.post(
            "/api/v1/admin/assignments",
            json=payload,
            headers=headers(csrf, "admin-assignment-replay-1"),
        )
        second = client.post(
            "/api/v1/admin/assignments",
            json=payload,
            headers=headers(csrf, "admin-assignment-replay-2"),
        )
    assert first.status_code == 201, first.text
    assert second.status_code == 201, second.text
    assert first.json()["id"] == second.json()["id"]
    with seeded.engine.connect() as connection:  # type: ignore[attr-defined]
        count = connection.execute(
            text(
                "SELECT count(*) FROM user_role_assignments "
                "WHERE user_id = :user AND role_id = :role"
            ),
            {"user": user_id(EMPLOYEE), "role": "2c000000-0000-4000-8000-000000000002"},
        ).scalar_one()
    assert count == 1


def test_role_permission_noop_is_idempotent(seeded: MigratedDb) -> None:
    grant_administrator(seeded.engine)
    with administrator_client(seeded) as client:
        csrf, _ = login(client, OWNER)
        roles = {item["code"]: item for item in client.get("/api/v1/admin/roles").json()["items"]}
        hr = roles["hr"]
        body = {"permission_codes": hr["permissions"], "expected_version": hr["version"]}
        first = client.put(
            "/api/v1/admin/roles/hr/permissions",
            json=body,
            headers=headers(csrf, "admin-role-noop-1"),
        )
        second = client.put(
            "/api/v1/admin/roles/hr/permissions",
            json=body,
            headers=headers(csrf, "admin-role-noop-2"),
        )
    assert first.status_code == 200, first.text
    assert second.status_code == 200, second.text
    assert first.json()["version"] == second.json()["version"] == hr["version"]


def test_unknown_permission_and_unit_are_rejected(seeded: MigratedDb) -> None:
    grant_administrator(seeded.engine)
    with administrator_client(seeded) as client:
        csrf, _ = login(client, OWNER)
        unknown = client.put(
            "/api/v1/admin/roles/hr/permissions",
            json={"permission_codes": ["not.a.permission"], "expected_version": 0},
            headers=headers(csrf, "admin-role-unknown"),
        )
        assert unknown.status_code == 422
        assert unknown.json()["code"] == "validation_failed"

        bad_unit = client.post(
            "/api/v1/admin/assignments",
            json={
                "user_id": str(user_id(EMPLOYEE)),
                "role_code": "manager",
                "scope_type": "org_unit",
                "scope_id": str(uuid4()),
                "valid_from": DEMO_UTC.isoformat(),
            },
            headers=headers(csrf, "admin-assignment-bad-unit"),
        )
        assert bad_unit.status_code == 422
        assert bad_unit.json()["code"] == "validation_failed"


def test_reference_label_validation_errors_are_problem_details(seeded: MigratedDb) -> None:
    grant_administrator(seeded.engine)
    with administrator_client(seeded) as client:
        csrf, _ = login(client, OWNER)
        missing_namespace = client.put(
            "/api/v1/admin/reference-labels/bogus_namespace/x/ru",
            json={"label": "X"},
            headers=headers(csrf, "admin-label-bad-ns"),
        )
        assert missing_namespace.status_code == 404
        assert missing_namespace.json()["code"] == "not_found"

        bad_locale = client.put(
            "/api/v1/admin/reference-labels/role/manager/zz",
            json={"label": "X"},
            headers=headers(csrf, "admin-label-bad-locale"),
        )
        assert bad_locale.status_code == 422
        assert bad_locale.json()["code"] == "validation_failed"

        closed_namespace = client.put(
            "/api/v1/admin/reference-labels/user_status/new_status/ru",
            json={"label": "X"},
            headers=headers(csrf, "admin-label-closed-ns"),
        )
        assert closed_namespace.status_code == 422
        assert "application/problem+json" in closed_namespace.headers["content-type"]


def test_idempotency_replay_returns_the_stored_response(seeded: MigratedDb) -> None:
    grant_administrator(seeded.engine)
    with administrator_client(seeded) as client:
        csrf, _ = login(client, OWNER)
        roles = {item["code"]: item for item in client.get("/api/v1/admin/roles").json()["items"]}
        hr = roles["hr"]
        body = {
            "permission_codes": sorted(set(hr["permissions"]) | {"admin.calendar.manage"}),
            "expected_version": hr["version"],
        }
        first = client.put(
            "/api/v1/admin/roles/hr/permissions",
            json=body,
            headers=headers(csrf, "admin-idem-role-1"),
        )
        second = client.put(
            "/api/v1/admin/roles/hr/permissions",
            json=body,
            headers=headers(csrf, "admin-idem-role-1"),
        )
    assert first.status_code == 200, first.text
    assert second.status_code == 200, second.text
    assert second.headers.get("Idempotency-Replayed") == "true"
    assert first.json() == second.json()

    with seeded.engine.connect() as connection:  # type: ignore[attr-defined]
        events = connection.execute(
            text(
                "SELECT count(*) FROM events WHERE event_type = 'role.updated' "
                "AND aggregate_id = :role"
            ),
            {"role": "2c000000-0000-4000-8000-000000000004"},
        ).scalar_one()
    assert events == 1


def test_idempotency_key_reuse_with_a_different_payload_conflicts(seeded: MigratedDb) -> None:
    grant_administrator(seeded.engine)
    with administrator_client(seeded) as client:
        csrf, _ = login(client, OWNER)
        first = client.put(
            "/api/v1/admin/roles/hr/permissions",
            json={"permission_codes": ["policy.read"], "expected_version": 0},
            headers=headers(csrf, "admin-idem-conflict"),
        )
        assert first.status_code == 200, first.text
        second = client.put(
            "/api/v1/admin/roles/hr/permissions",
            json={"permission_codes": ["admin.role.manage"], "expected_version": 1},
            headers=headers(csrf, "admin-idem-conflict"),
        )
    assert second.status_code == 409
    assert second.json()["code"] == "idempotency_key_reused"


def test_assignment_replay_with_the_same_key_does_not_duplicate(seeded: MigratedDb) -> None:
    grant_administrator(seeded.engine)
    body = {
        "user_id": str(user_id(EMPLOYEE)),
        "role_code": "manager",
        "scope_type": "org_unit",
        "scope_id": "02000000-0000-4000-8000-000000000003",
        "valid_from": (DEMO_UTC - timedelta(days=1)).isoformat(),
        "reason": "acting manager",
    }
    with administrator_client(seeded) as client:
        csrf, _ = login(client, OWNER)
        first = client.post(
            "/api/v1/admin/assignments",
            json=body,
            headers=headers(csrf, "admin-idem-assignment-1"),
        )
        second = client.post(
            "/api/v1/admin/assignments",
            json=body,
            headers=headers(csrf, "admin-idem-assignment-1"),
        )
    assert first.status_code == 201, first.text
    assert second.status_code == 201, second.text
    assert second.headers.get("Idempotency-Replayed") == "true"
    assert first.json()["id"] == second.json()["id"]
    with seeded.engine.connect() as connection:  # type: ignore[attr-defined]
        count = connection.execute(
            text(
                "SELECT count(*) FROM user_role_assignments "
                "WHERE user_id = :user AND role_id = :role"
            ),
            {"user": user_id(EMPLOYEE), "role": "2c000000-0000-4000-8000-000000000002"},
        ).scalar_one()
    assert count == 1


def test_admin_permission_requires_a_company_scoped_assignment(seeded: MigratedDb) -> None:
    narrow_role = UUID("2c000000-0000-4000-8000-0000000000b1")
    with Session(seeded.engine) as session, session.begin():  # type: ignore[arg-type]
        SqlRoleRepository(session).add(
            Role.create(
                role_id=narrow_role,
                organization_id=ORG_ID,
                code="narrow_admin",
                scope_kind=RoleScopeKind.COMPANY,
                rank=80,
                is_system=False,
                permission_codes={"admin.role.manage"},
            )
        )
        SqlUserRoleAssignmentRepository(session).add(
            UserRoleAssignment.grant(
                assignment_id=uuid4(),
                user_id=user_id(EMPLOYEE),
                role_id=narrow_role,
                scope_type=AssignmentScope.SELF,
                valid_from=DEMO_UTC - timedelta(days=1),
            )
        )
    with administrator_client(seeded) as client:
        login(client, EMPLOYEE)
        denied = client.get("/api/v1/admin/roles")
    assert denied.status_code == 403
    assert denied.json()["code"] == "forbidden"


def test_admin_role_assignment_must_be_company_scoped(seeded: MigratedDb) -> None:
    grant_administrator(seeded.engine)
    with administrator_client(seeded) as client:
        csrf, _ = login(client, OWNER)
        rejected = client.post(
            "/api/v1/admin/assignments",
            json={
                "user_id": str(user_id(EMPLOYEE)),
                "role_code": "admin",
                "scope_type": "self",
                "valid_from": DEMO_UTC.isoformat(),
            },
            headers=headers(csrf, "admin-assignment-narrow"),
        )
    assert rejected.status_code == 422
    assert rejected.json()["code"] == "validation_failed"


def test_failed_mutation_rolls_back_its_idempotency_claim(seeded: MigratedDb) -> None:
    grant_administrator(seeded.engine)
    with administrator_client(seeded) as client:
        csrf, _ = login(client, OWNER)
        roles = {item["code"]: item for item in client.get("/api/v1/admin/roles").json()["items"]}
        hr = roles["hr"]
        stale = client.put(
            "/api/v1/admin/roles/hr/permissions",
            json={"permission_codes": hr["permissions"], "expected_version": 999},
            headers=headers(csrf, "admin-idem-failed-1"),
        )
        assert stale.status_code == 409
        retried = client.put(
            "/api/v1/admin/roles/hr/permissions",
            json={
                "permission_codes": sorted(set(hr["permissions"]) | {"admin.calendar.manage"}),
                "expected_version": hr["version"],
            },
            headers=headers(csrf, "admin-idem-failed-1"),
        )
    assert retried.status_code == 200, retried.text
    assert retried.headers.get("Idempotency-Replayed") is None
