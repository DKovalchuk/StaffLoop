"""AC-12 agent tools: two-phase, single-use confirm tokens, re-validation, scopes, parity."""

from __future__ import annotations

from datetime import UTC, timedelta
from uuid import UUID, uuid4

import pytest
import yaml
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from staffloop.bootstrap.seed.employment import employee_id
from staffloop.bootstrap.seed.personas import ORG_ID, user_id
from staffloop.core.clock import FixedClock
from staffloop.domain.administration.assignment import AssignmentScope, UserRoleAssignment
from staffloop.domain.administration.role import Role, RoleScopeKind
from staffloop.infrastructure.db.repositories.administration import (
    SqlRoleRepository,
    SqlUserRoleAssignmentRepository,
)
from tests.acceptance.request_api import DEMO, client_for, login
from tests.integration.support import ROOT, MigratedDb

pytestmark = pytest.mark.acceptance

OWNER = 14
EMPLOYEE = 7
ADMIN_ROLE_ID = UUID("2c000000-0000-4000-8000-0000000000c1")
SPEC = ROOT / "SPEC" / "12_AGENT_TOOLS.yaml"
UNIT_ID = UUID("02000000-0000-4000-8000-000000000003")
ARGS = {
    "absence_type": "annual",
    "start_date": "2026-09-07",
    "end_date": "2026-09-09",
    "reason": "ac12 scenario",
}


def grant_administrator(engine: object) -> None:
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
                valid_from=DEMO.astimezone(UTC) - timedelta(days=1),
                reason="ac12 acceptance",
            )
        )


def issue_token(
    client: TestClient, csrf: str, *, user: int, scopes: list[str], key: str
) -> tuple[str, UUID]:
    response = client.post(
        "/api/v1/admin/agent-tokens",
        json={
            "user_id": str(user_id(user)),
            "name": f"ac12-{user}",
            "scopes": scopes,
            "ttl_hours": 8,
        },
        headers={"X-CSRF-Token": csrf, "Idempotency-Key": key},
    )
    assert response.status_code == 201, response.text
    return str(response.json()["token"]), UUID(str(response.json()["token_view"]["id"]))


def call(
    client: TestClient,
    token: str,
    arguments: dict[str, object],
    *,
    tool: str = "propose_leave",
    dry_run: bool = False,
    key: str | None = None,
    preview: dict[str, object] | None = None,
) -> object:
    headers = {"Authorization": f"Bearer {token}"}
    if key is not None:
        headers["Idempotency-Key"] = key
    body: dict[str, object] = {"arguments": arguments, "dry_run": dry_run}
    if preview is not None:
        body["confirm_token"] = preview["confirm_token"]
        body["preview_hash"] = preview["preview_hash"]
    return client.post(f"/api/v1/agent/tools/{tool}", json=body, headers=headers)


def count_requests(seeded: MigratedDb) -> int:
    with seeded.engine.connect() as connection:  # type: ignore[attr-defined]
        return int(connection.execute(text("SELECT count(*) FROM requests")).scalar_one())


def audit_rows(seeded: MigratedDb, *, action: str, token_id: UUID) -> list[dict[str, object]]:
    with seeded.engine.connect() as connection:  # type: ignore[attr-defined]
        return [
            dict(row)
            for row in connection.execute(
                text(
                    "SELECT actor_type, actor_user_id, agent_token_id, on_behalf_of_user_id, "
                    "correlation_id, outcome, error_code FROM audit_logs "
                    "WHERE action = :action AND agent_token_id = :token ORDER BY chain_seq"
                ),
                {"action": action, "token": token_id},
            ).mappings()
        ]


def setup(seeded: MigratedDb) -> TestClient:
    grant_administrator(seeded.engine)
    return client_for(seeded)


def test_ac12_two_phase_leave_executes_exactly_once(seeded: MigratedDb) -> None:
    client = setup(seeded)
    with client:
        token, token_id = issue_token(
            client, login(client, OWNER), user=EMPLOYEE, scopes=["employee"], key="ac12-token-once"
        )
        before = count_requests(seeded)
        dry = call(client, token, ARGS, dry_run=True)
        assert dry.status_code == 200, dry.text
        body = dry.json()
        assert body["status"] == "preview"
        assert body["confirm_token"]
        assert body["preview_hash"].startswith("sha256:")
        assert body["trace"]["facts_hash"]
        assert body["preview"]["route"] in {"auto_approved", "pending_manager"}
        assert count_requests(seeded) == before
        previews = audit_rows(seeded, action="agent.propose_leave.preview", token_id=token_id)
        assert previews and previews[-1]["outcome"] == "success"

        confirm = call(client, token, ARGS, key="ac12-key-k", preview=body)
        assert confirm.status_code == 200, confirm.text
        applied = confirm.json()
        assert applied["status"] == "applied"
        assert applied["idempotency"]["replayed"] is False
        assert count_requests(seeded) == before + 1

        replay = call(client, token, ARGS, key="ac12-key-k", preview=body)
        assert replay.status_code == 200, replay.text
        assert replay.json()["idempotency"]["replayed"] is True
        assert replay.json()["result"]["request_id"] == applied["result"]["request_id"]
        assert count_requests(seeded) == before + 1

        confirms = audit_rows(seeded, action="agent.propose_leave.confirm", token_id=token_id)
        assert confirms and confirms[-1]["outcome"] == "success"
        assert confirms[-1]["actor_type"] == "agent"
        assert confirms[-1]["actor_user_id"] is None
        assert confirms[-1]["on_behalf_of_user_id"] == user_id(EMPLOYEE)
        assert confirms[-1]["correlation_id"] is not None


def test_ac12_expired_confirm_token_is_rejected(seeded: MigratedDb) -> None:
    client = setup(seeded)
    with client:
        token, _ = issue_token(
            client,
            login(client, OWNER),
            user=EMPLOYEE,
            scopes=["employee"],
            key="ac12-token-expired",
        )
        before = count_requests(seeded)
        preview = call(client, token, ARGS, dry_run=True).json()
        client.app.state.clock = FixedClock(DEMO + timedelta(seconds=601))
        expired = call(client, token, ARGS, key="ac12-key-expired", preview=preview)
        assert expired.status_code == 410, expired.text
        assert expired.json()["code"] == "confirm_token_expired"
        assert count_requests(seeded) == before


def test_ac12_consumed_confirm_token_is_single_use(seeded: MigratedDb) -> None:
    client = setup(seeded)
    with client:
        token, _ = issue_token(
            client,
            login(client, OWNER),
            user=EMPLOYEE,
            scopes=["employee"],
            key="ac12-token-consumed",
        )
        before = count_requests(seeded)
        preview = call(client, token, ARGS, dry_run=True).json()
        first = call(client, token, ARGS, key="ac12-key-consumed-1", preview=preview)
        assert first.status_code == 200, first.text
        second = call(client, token, ARGS, key="ac12-key-consumed-2", preview=preview)
        assert second.status_code == 409, second.text
        assert second.json()["code"] == "confirm_token_consumed"
        assert count_requests(seeded) == before + 1


def test_ac12_server_revalidates_facts_at_confirm(seeded: MigratedDb) -> None:
    client = setup(seeded)
    with client:
        token, token_id = issue_token(
            client, login(client, OWNER), user=13, scopes=["employee"], key="ac12-token-stale"
        )
        args = {**ARGS, "start_date": "2026-11-09", "end_date": "2026-11-10"}
        before = count_requests(seeded)
        dry = call(client, token, args, dry_run=True)
        assert dry.status_code == 200, dry.text
        preview = dry.json()
        assert preview["trace"]["outcome"]
        assert "reason_code" in preview["trace"]
        with seeded.engine.begin() as connection:
            connection.execute(
                text(
                    "UPDATE leave_balances SET used_days = used_days + 1, version = version + 1 "
                    "WHERE employee_id = (SELECT id FROM employees WHERE person_id = "
                    "(SELECT person_id FROM users WHERE id = :user)) "
                    "AND absence_type_id = (SELECT id FROM absence_types WHERE code = 'annual')"
                ),
                {"user": user_id(13)},
            )
        stale = call(client, token, args, key="ac12-key-stale", preview=preview)
        assert stale.status_code == 409, stale.text
        assert stale.json()["code"] == "preview_stale"
        assert count_requests(seeded) == before
        confirms = audit_rows(seeded, action="agent.propose_leave.confirm", token_id=token_id)
        assert confirms and confirms[-1]["outcome"] == "error"
        assert confirms[-1]["error_code"] == "preview_stale"


def test_ac12_revoked_token_is_denied_and_audited(seeded: MigratedDb) -> None:
    client = setup(seeded)
    with client:
        owner_csrf = login(client, OWNER)
        token, token_id = issue_token(
            client, owner_csrf, user=EMPLOYEE, scopes=["employee"], key="ac12-token-revoke"
        )
        revoked = client.post(
            f"/api/v1/admin/agent-tokens/{token_id}/revoke",
            json={"expected_version": 0, "reason": "ac12"},
            headers={"X-CSRF-Token": owner_csrf, "Idempotency-Key": "ac12-revoke-0001"},
        )
        assert revoked.status_code == 200, revoked.text
        denied = call(client, token, ARGS, dry_run=True)
        assert denied.status_code == 401, denied.text
        assert denied.json()["code"] == "token_revoked"
        rows = audit_rows(seeded, action="agent.authenticate", token_id=token_id)
        assert rows and rows[-1]["outcome"] == "denied"
        assert rows[-1]["error_code"] == "token_revoked"


def test_ac12_scope_limit_is_denied_and_audited(seeded: MigratedDb) -> None:
    client = setup(seeded)
    with client:
        token, token_id = issue_token(
            client,
            login(client, OWNER),
            user=EMPLOYEE,
            scopes=["candidate_token"],
            key="ac12-token-scope",
        )
        before = count_requests(seeded)
        denied = call(client, token, ARGS, dry_run=True)
        assert denied.status_code == 403, denied.text
        assert denied.json()["code"] == "scope_insufficient"
        assert count_requests(seeded) == before
        rows = audit_rows(seeded, action="agent.propose_leave", token_id=token_id)
        assert rows and rows[-1]["outcome"] == "denied"
        assert rows[-1]["error_code"] == "scope_insufficient"
        assert rows[-1]["on_behalf_of_user_id"] == user_id(EMPLOYEE)


def test_ac12_registry_matches_spec_and_no_tool_5xx(seeded: MigratedDb) -> None:
    catalog = yaml.safe_load(SPEC.read_text(encoding="utf-8"))["tool_catalog"]
    expected = sorted(catalog["mutations"] + catalog["read_only"])
    assert len(expected) == catalog["counts"]["total"] == 15

    client = setup(seeded)
    with client:
        names = sorted(client.app.state.agent_tools.names())
        assert names == expected
        token, _ = issue_token(
            client,
            login(client, OWNER),
            user=1,
            scopes=[
                "employee",
                "manager",
                "director",
                "hr",
                "interviewer",
                "candidate_token",
                "accountant",
                "task_owner",
            ],
            key="ac12-token-parity",
        )
        for name in expected:
            is_mutation = name in catalog["mutations"]
            response = call(client, token, {}, tool=name, dry_run=is_mutation)
            assert response.status_code < 500, f"{name}: {response.status_code}"
            assert response.status_code != 404, f"{name} is not routed"


def test_ac12_read_tool_parity_fields(seeded: MigratedDb) -> None:
    client = setup(seeded)
    with client:
        token, _ = issue_token(
            client,
            login(client, OWNER),
            user=EMPLOYEE,
            scopes=["employee"],
            key="ac12-token-parity-read",
        )
        availability = call(
            client,
            token,
            {
                "date_range": {"start_date": "2026-08-17", "end_date": "2026-08-20"},
                "absence_type": "annual",
                "employee_ids": [str(employee_id(EMPLOYEE)), str(employee_id(4))],
                "org_unit_id": str(UNIT_ID),
            },
            tool="check_availability",
        )
        assert availability.status_code == 200, availability.text
        result = availability.json()["result"]
        assert result["coverage"]["status"] in {"covered", "at_risk", "uncovered"}
        assert "coverage_by_unit" in result

        for direction in ("earlier", "later", "nearest"):
            alternatives = call(
                client,
                token,
                {
                    "absence_type": "annual",
                    "date_range": {"start_date": "2026-08-17", "end_date": "2026-08-20"},
                    "constraints": {"prefer_direction": direction},
                    "limit": 3,
                },
                tool="suggest_alternatives",
            )
            assert alternatives.status_code == 200, alternatives.text
            assert alternatives.json()["result"]["deterministic"] is True
