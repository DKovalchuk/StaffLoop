"""`accept_offer` agent tool: offer-token bearer, CIM, replay and public audit (T21c)."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from staffloop.application.hiring.offers import CreateOffer
from staffloop.bootstrap.app import create_app
from staffloop.bootstrap.documents_registry import ensure_document_templates
from staffloop.bootstrap.seed import seed_all
from staffloop.bootstrap.seed.personas import ORG_ID, user_id
from staffloop.bootstrap.settings import Settings
from staffloop.core.clock import FixedClock
from staffloop.domain.administration.assignment import AssignmentScope, UserRoleAssignment
from staffloop.domain.administration.role import Role, RoleScopeKind
from staffloop.domain.hiring.offer import OfferStatus
from staffloop.infrastructure.db.repositories.administration import (
    SqlRoleRepository,
    SqlUserRoleAssignmentRepository,
)
from staffloop.infrastructure.db.tables.hiring import candidates
from staffloop.infrastructure.db.uow import SqlUnitOfWorkFactory
from tests.integration.support import ROOT, MigratedDb

pytestmark = pytest.mark.integration

LOCAL = ZoneInfo("Europe/Chisinau")
DEMO = datetime(2026, 6, 15, 9, 0, tzinfo=LOCAL)
MANIFEST = ROOT / "templates" / "documents" / "manifest.json"
OWNER = 14
DIRECTOR = 1
REQUISITION_ID = UUID("18000000-0000-4000-8000-000000000001")
CANDIDATE_ID = UUID("19000000-0000-4000-8000-000000000001")
OTHER_CANDIDATE_ID = UUID("19000000-0000-4000-8000-000000000002")
POSITION_ID = UUID("03000000-0000-4000-8000-000000000005")
SCHEDULE_ID = UUID("08000000-0000-4000-8000-000000000001")
ADMIN_ROLE_ID = UUID("2c000000-0000-4000-8000-0000000000f3")
NAME = "Alexandru Ursu"
OTHER_NAME = "Diana Popa"


@pytest.fixture
def seeded(migrated_db: MigratedDb) -> MigratedDb:
    seed_all(migrated_db.engine)
    ensure_document_templates(
        migrated_db.engine, organization_id=ORG_ID, manifest=MANIFEST, now=DEMO
    )
    with Session(migrated_db.engine) as session, session.begin():
        session.execute(
            sa.update(candidates)
            .where(candidates.c.id.in_([CANDIDATE_ID, OTHER_CANDIDATE_ID]))
            .values(status="decision", version=candidates.c.version + 1)
        )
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
                valid_from=DEMO.astimezone(UTC) - timedelta(days=1),
                reason="accept_offer tool test administrator",
            )
        )


def client(seeded: MigratedDb, tmp_path: Path) -> TestClient:
    settings = Settings(
        _env_file=None,
        app_env="test",
        secret_key="test-secret-key",
        database_url=seeded.engine.url.render_as_string(hide_password=False),
        demo_mode=True,
        offline=True,
        documents_root=str(tmp_path),
        templates_root=str(ROOT),
    )
    app = create_app(settings)
    app.state.clock = FixedClock(DEMO)
    return TestClient(app)


def create_offer(seeded: MigratedDb, candidate_id: UUID, *, key: str) -> tuple[str, UUID]:
    result = CreateOffer(SqlUnitOfWorkFactory(seeded.engine), clock=FixedClock(DEMO)).execute(
        actor_user_id=user_id(DIRECTOR),
        candidate_id=candidate_id,
        requisition_id=REQUISITION_ID,
        position_id=POSITION_ID,
        start_date=date(2026, 7, 6),
        salary=Decimal("15000"),
        currency="MDL",
        probation_months=3,
        work_schedule_id=SCHEDULE_ID,
        end_date=date(2027, 1, 6),
        expires_at=datetime(2026, 7, 1, 17, 0, tzinfo=LOCAL),
        send=True,
        locale="ro",
        idempotency_key=key,
        request_hash=("c" * 64),
        method="POST",
        path="/api/v1/hr/offers",
    )
    assert result.token is not None
    return result.token, UUID(str(result.body["id"]))


def arguments(token: str, name: str = NAME, locale: str = "ro") -> dict[str, Any]:
    return {"offer_token": token, "full_name": name, "consent": True, "locale": locale}


def call(
    api: TestClient,
    token: str,
    payload: dict[str, Any],
    *,
    dry_run: bool,
    key: str | None = None,
    preview: dict[str, Any] | None = None,
) -> Any:
    headers = {"Authorization": f"Bearer {token}"}
    if key is not None:
        headers["Idempotency-Key"] = key
    body: dict[str, Any] = {"arguments": payload, "dry_run": dry_run}
    if preview is not None:
        body["confirm_token"] = preview["confirm_token"]
        body["preview_hash"] = preview["preview_hash"]
    return api.post("/api/v1/agent/tools/accept_offer", json=body, headers=headers)


def count(engine: object, table: str) -> int:
    with engine.connect() as connection:  # type: ignore[attr-defined]
        return int(connection.execute(text(f"SELECT count(*) FROM {table}")).scalar_one())


def test_preview_confirm_replay_and_public_audit(seeded: MigratedDb, tmp_path: Path) -> None:
    token, offer_id = create_offer(seeded, CANDIDATE_ID, key="accept-offer-create-0001")
    employees_before = count(seeded.engine, "employees")
    contracts_before = count(seeded.engine, "employment_contracts")
    documents_before = count(seeded.engine, "documents")
    with client(seeded, tmp_path) as api:
        preview_response = call(api, token, arguments(token), dry_run=True)
        assert preview_response.status_code == 200, preview_response.text
        preview = preview_response.json()["preview"]
        assert preview["offer_id"] == str(offer_id)
        assert preview["candidate_id"] == str(CANDIDATE_ID)
        assert preview["candidate_full_name"] == NAME
        assert preview["start_date"] == "2026-07-06"
        assert preview["position_id"] == str(POSITION_ID)
        assert preview["employee_preview"]["status"] == "active"
        assert preview["employee_preview"]["org_unit_id"] == "02000000-0000-4000-8000-000000000003"
        assert preview["onboarding_task_titles"] == [
            "Semnează contractul individual de muncă (CIM)",
            "Creează contul",
            "Înregistrează salariatul în payroll",
        ]
        assert preview["documents"] == []
        assert preview["warnings"] == []
        assert count(seeded.engine, "employees") == employees_before
        assert count(seeded.engine, "employment_contracts") == contracts_before
        assert count(seeded.engine, "documents") == documents_before
        with seeded.engine.connect() as connection:
            assert (
                connection.execute(
                    text(
                        "SELECT count(*) FROM audit_logs WHERE action = 'agent.accept_offer.confirm'"
                    )
                ).scalar_one()
                == 0
            )

        confirmed = call(
            api,
            token,
            arguments(token),
            dry_run=False,
            key="accept-offer-confirm-0001",
            preview=preview_response.json(),
        )
        assert confirmed.status_code == 200, confirmed.text
        applied = confirmed.json()
        result = applied["result"]
        assert applied["idempotency"]["replayed"] is False
        assert result["offer_id"] == str(offer_id)
        assert result["offer_status"] == "accepted"
        assert result["candidate_id"] == str(CANDIDATE_ID)
        assert result["candidate_status"] == "hired"
        assert result["contract_id"]
        assert len(result["onboarding_task_ids"]) == 3
        assert len(result["document_ids"]) == 1
        assert result["accepted_at"]
        assert count(seeded.engine, "employees") == employees_before + 1
        assert count(seeded.engine, "employment_contracts") == contracts_before + 1
        assert count(seeded.engine, "documents") == documents_before + 1
        with seeded.engine.connect() as connection:
            offer_status = connection.execute(
                text("SELECT status FROM offers WHERE id = :id"), {"id": offer_id}
            ).scalar_one()
            candidate_status = connection.execute(
                text("SELECT status FROM candidates WHERE id = :id"), {"id": CANDIDATE_ID}
            ).scalar_one()
            document_family = connection.execute(
                text("SELECT family FROM documents WHERE id = :id"),
                {"id": result["document_ids"][0]},
            ).scalar_one()
        assert offer_status == OfferStatus.ACCEPTED.value
        assert candidate_status == "hired"
        assert document_family == "cim"

        replay = call(
            api,
            token,
            arguments(token),
            dry_run=False,
            key="accept-offer-confirm-0001",
            preview=preview_response.json(),
        )
        assert replay.status_code == 200, replay.text
        assert replay.json()["idempotency"]["replayed"] is True
        assert replay.json()["result"]["employee_id"] == result["employee_id"]
        assert replay.json()["result"]["document_ids"] == result["document_ids"]
        assert count(seeded.engine, "employees") == employees_before + 1

        consumed = call(
            api,
            token,
            arguments(token),
            dry_run=False,
            key="accept-offer-confirm-0002",
            preview=preview_response.json(),
        )
        assert consumed.status_code == 409
        assert consumed.json()["code"] == "confirm_token_consumed"

        already = call(api, token, arguments(token), dry_run=True)
        assert already.status_code == 409
        assert already.json()["code"] == "offer_already_accepted"

    with seeded.engine.connect() as connection:
        rows = (
            connection.execute(
                text(
                    "SELECT actor_type, actor_user_id, agent_token_id, action, "
                    "correlation_id, after_state FROM audit_logs "
                    "WHERE action LIKE 'agent.accept_offer.%' ORDER BY chain_seq"
                )
            )
            .mappings()
            .all()
        )
    assert {row["action"] for row in rows} == {
        "agent.accept_offer.preview",
        "agent.accept_offer.confirm",
    }
    assert all(row["actor_type"] == "agent" for row in rows)
    assert all(row["actor_user_id"] is None for row in rows)
    assert all(row["agent_token_id"] is None for row in rows)
    assert all(row["correlation_id"] is not None for row in rows)
    assert all(row["after_state"]["public_token"] is True for row in rows)
    assert all(row["after_state"]["offer_id"] == str(offer_id) for row in rows)
    assert all(token not in str(row["after_state"]) for row in rows)


def test_preview_errors_unknown_expired_and_name_mismatch(
    seeded: MigratedDb, tmp_path: Path
) -> None:
    token, offer_id = create_offer(seeded, CANDIDATE_ID, key="accept-offer-errors-0001")
    with client(seeded, tmp_path) as api:
        unknown = "x" * 40
        response = call(api, unknown, arguments(unknown), dry_run=True)
        assert response.status_code == 401
        assert response.json()["code"] == "offer_token_invalid"

        mismatch = call(api, token, arguments(token, name="Wrong Person"), dry_run=True)
        assert mismatch.status_code == 422
        assert mismatch.json()["code"] == "validation_failed"

        no_consent = call(api, token, {**arguments(token), "consent": False}, dry_run=True)
        assert no_consent.status_code == 422

        body_token = call(api, token, arguments("y" * 40), dry_run=True)
        assert body_token.status_code == 401
        assert body_token.json()["code"] == "offer_token_invalid"

        api.app.state.clock = FixedClock(datetime(2026, 7, 2, 9, 0, tzinfo=LOCAL))
        expired = call(api, token, arguments(token), dry_run=True)
        assert expired.status_code == 410
        assert expired.json()["code"] == "offer_expired"


def test_confirm_token_is_bound_to_the_offer_and_expires(
    seeded: MigratedDb, tmp_path: Path
) -> None:
    token_a, _ = create_offer(seeded, CANDIDATE_ID, key="accept-offer-token-a")
    token_b, _ = create_offer(seeded, OTHER_CANDIDATE_ID, key="accept-offer-token-b")
    employees_before = count(seeded.engine, "employees")
    with client(seeded, tmp_path) as api:
        preview_a = call(api, token_a, arguments(token_a), dry_run=True).json()
        foreign = call(
            api,
            token_b,
            arguments(token_b, name=OTHER_NAME),
            dry_run=False,
            key="accept-offer-foreign-0001",
            preview=preview_a,
        )
        assert foreign.status_code == 409
        assert foreign.json()["code"] == "confirm_token_invalid"
        assert count(seeded.engine, "employees") == employees_before

        mismatch = call(
            api,
            token_a,
            arguments(token_a),
            dry_run=False,
            key="accept-offer-mismatch-0001",
            preview={**preview_a, "preview_hash": "sha256:" + "0" * 64},
        )
        assert mismatch.status_code == 409
        assert mismatch.json()["code"] == "preview_mismatch"

        preview_expiring = call(api, token_a, arguments(token_a), dry_run=True).json()
        api.app.state.clock = FixedClock(DEMO + timedelta(seconds=601))
        expired = call(
            api,
            token_a,
            arguments(token_a),
            dry_run=False,
            key="accept-offer-expired-0001",
            preview=preview_expiring,
        )
        assert expired.status_code == 410
        assert expired.json()["code"] == "confirm_token_expired"
        assert count(seeded.engine, "employees") == employees_before


def test_accept_offer_scope_bindings_and_tool_swap(seeded: MigratedDb, tmp_path: Path) -> None:
    grant_agent_administrator(seeded.engine)
    token, _ = create_offer(seeded, CANDIDATE_ID, key="accept-offer-scope-0001")
    with client(seeded, tmp_path) as api:
        csrf = api.post(
            "/api/v1/auth/login", json={"mode": "demo", "user_id": str(user_id(OWNER))}
        ).json()["csrf_token"]
        issued = api.post(
            "/api/v1/admin/agent-tokens",
            json={
                "user_id": str(user_id(DIRECTOR)),
                "name": "accept-offer-agent",
                "scopes": ["hr"],
                "ttl_hours": 8,
            },
            headers={"X-CSRF-Token": csrf, "Idempotency-Key": "accept-offer-agent-token"},
        )
        assert issued.status_code == 201, issued.text
        agent_token = issued.json()["token"]
        agent_response = api.post(
            "/api/v1/agent/tools/accept_offer",
            json={"arguments": arguments(token), "dry_run": True},
            headers={"Authorization": f"Bearer {agent_token}"},
        )
        assert agent_response.status_code == 403
        assert agent_response.json()["code"] == "scope_insufficient"

        swapped = api.post(
            "/api/v1/agent/tools/get_balance",
            json={"arguments": {}, "dry_run": False},
            headers={"Authorization": f"Bearer {token}"},
        )
        assert swapped.status_code == 401

        limited = [call(api, token, arguments(token), dry_run=True) for _ in range(10)]
        blocked = call(api, token, arguments(token), dry_run=True)
    assert all(response.status_code == 200 for response in limited)
    assert blocked.status_code == 429
    assert blocked.json()["code"] == "rate_limited"
    assert blocked.headers["retry-after"]
