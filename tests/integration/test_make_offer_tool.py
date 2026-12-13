"""`make_offer` agent tool: preview, DOCX confirm, replay, audit and scopes (T21b)."""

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
DEMO_UTC = datetime(2026, 6, 15, 6, 0, tzinfo=UTC)
MANIFEST = ROOT / "templates" / "documents" / "manifest.json"
OWNER = 14
DIRECTOR = 1
EMPLOYEE = 6
REQUISITION_ID = UUID("18000000-0000-4000-8000-000000000001")
CANDIDATE_ID = UUID("19000000-0000-4000-8000-000000000001")
POSITION_ID = UUID("03000000-0000-4000-8000-000000000005")
SCHEDULE_ID = UUID("08000000-0000-4000-8000-000000000001")
ADMIN_ROLE_ID = UUID("2c000000-0000-4000-8000-0000000000f3")
ARGUMENTS: dict[str, Any] = {
    "candidate_id": str(CANDIDATE_ID),
    "requisition_id": str(REQUISITION_ID),
    "position_id": str(POSITION_ID),
    "start_date": "2026-07-06",
    "salary": {"amount": "15000.00", "currency": "MDL"},
    "probation_months": 3,
    "work_schedule_id": str(SCHEDULE_ID),
    "end_date": "2027-01-06",
    "expires_at": "2026-07-01T17:00:00+03:00",
    "locale": "ro",
}


@pytest.fixture
def seeded(migrated_db: MigratedDb) -> MigratedDb:
    seed_all(migrated_db.engine)
    ensure_document_templates(
        migrated_db.engine, organization_id=ORG_ID, manifest=MANIFEST, now=DEMO
    )
    with Session(migrated_db.engine) as session, session.begin():
        session.execute(
            sa.update(candidates)
            .where(candidates.c.id == CANDIDATE_ID)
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
                valid_from=DEMO_UTC - timedelta(days=1),
                reason="make_offer tool test administrator",
            )
        )


def agent_client(seeded: MigratedDb, tmp_path: Path) -> TestClient:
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


def login(client: TestClient, index: int) -> str:
    response = client.post(
        "/api/v1/auth/login", json={"mode": "demo", "user_id": str(user_id(index))}
    )
    assert response.status_code == 200, response.text
    return response.json()["csrf_token"]


def issue_token(
    client: TestClient, csrf: str, *, user: int, scopes: list[str], key: str
) -> dict[str, Any]:
    response = client.post(
        "/api/v1/admin/agent-tokens",
        json={
            "user_id": str(user_id(user)),
            "name": f"offer-{user}",
            "scopes": scopes,
            "ttl_hours": 8,
        },
        headers={"X-CSRF-Token": csrf, "Idempotency-Key": key},
    )
    assert response.status_code == 201, response.text
    return response.json()


def call_tool(
    client: TestClient,
    raw_token: str,
    arguments: dict[str, Any],
    *,
    dry_run: bool,
    key: str | None = None,
    preview: dict[str, Any] | None = None,
    preview_hash: str | None = None,
) -> Any:
    headers = {"Authorization": f"Bearer {raw_token}"}
    if key is not None:
        headers["Idempotency-Key"] = key
    body: dict[str, Any] = {"arguments": arguments, "dry_run": dry_run}
    if preview is not None:
        body["confirm_token"] = preview["confirm_token"]
        body["preview_hash"] = preview["preview_hash"]
    if preview_hash is not None:
        body["confirm_token"] = (preview or {})["confirm_token"]
        body["preview_hash"] = preview_hash
    return client.post("/api/v1/agent/tools/make_offer", json=body, headers=headers)


def count(engine: object, table: str) -> int:
    with engine.connect() as connection:  # type: ignore[attr-defined]
        return int(connection.execute(text(f"SELECT count(*) FROM {table}")).scalar_one())


def test_make_offer_preview_confirm_replay_and_audit(seeded: MigratedDb, tmp_path: Path) -> None:
    grant_agent_administrator(seeded.engine)
    with agent_client(seeded, tmp_path) as client:
        owner_csrf = login(client, OWNER)
        token = issue_token(
            client, owner_csrf, user=DIRECTOR, scopes=["hr"], key="make-offer-token"
        )
        raw = str(token["token"])
        token_id = UUID(str(token["token_view"]["id"]))
        offers_before = count(seeded.engine, "offers")
        documents_before = count(seeded.engine, "documents")

        preview_response = call_tool(client, raw, ARGUMENTS, dry_run=True)
        assert preview_response.status_code == 200, preview_response.text
        preview = preview_response.json()
        body = preview["preview"]
        assert body["candidate_id"] == str(CANDIDATE_ID)
        assert body["offer_preview"]["probation_months"] == 3
        assert body["offer_preview"]["probation_end_date"] == "2026-10-06"
        assert body["offer_preview"]["salary"] == {"amount": "15000.00", "currency": "MDL"}
        assert body["documents"] == [{"family": "offer", "locale": "ro", "template_version": 1}]
        assert body["checks"]["candidate_status"] == "decision"
        assert body["checks"]["requisition_open"] is True
        assert count(seeded.engine, "offers") == offers_before
        assert count(seeded.engine, "documents") == documents_before
        with seeded.engine.connect() as connection:
            assert (
                connection.execute(
                    text("SELECT count(*) FROM audit_logs WHERE action = 'offer.create'")
                ).scalar_one()
                == 0
            )
            assert (
                connection.execute(
                    text("SELECT count(*) FROM audit_logs WHERE action = 'document.generated'")
                ).scalar_one()
                == 0
            )

        confirmed = call_tool(
            client,
            raw,
            ARGUMENTS,
            dry_run=False,
            key="make-offer-confirm-0001",
            preview=preview,
        )
        assert confirmed.status_code == 200, confirmed.text
        applied = confirmed.json()
        result = applied["result"]
        assert applied["idempotency"]["replayed"] is False
        assert result["status"] == "sent"
        assert result["candidate_status"] == "offer_sent"
        assert result["candidate_id"] == str(CANDIDATE_ID)
        assert result["probation_end_date"] == "2026-10-06"
        assert result["document"]["family"] == "offer"
        assert result["document"]["locale"] == "ro"
        assert result["document"]["template_version"] == 1
        assert len(result["document"]["sha256"]) == 64
        assert count(seeded.engine, "offers") == offers_before + 1
        assert count(seeded.engine, "documents") == documents_before + 1

        replay = call_tool(
            client,
            raw,
            ARGUMENTS,
            dry_run=False,
            key="make-offer-confirm-0001",
            preview=preview,
        )
        assert replay.status_code == 200, replay.text
        assert replay.json()["idempotency"]["replayed"] is True
        assert replay.json()["result"]["offer_id"] == result["offer_id"]
        assert replay.json()["result"]["document"] == result["document"]
        assert count(seeded.engine, "offers") == offers_before + 1
        assert count(seeded.engine, "documents") == documents_before + 1

    with seeded.engine.connect() as connection:
        rows = (
            connection.execute(
                text(
                    "SELECT actor_type, on_behalf_of_user_id, action, after_state "
                    "FROM audit_logs WHERE agent_token_id = :token "
                    "AND action LIKE 'agent.make_offer.%' ORDER BY chain_seq"
                ),
                {"token": token_id},
            )
            .mappings()
            .all()
        )
    assert {row["action"] for row in rows} == {
        "agent.make_offer.preview",
        "agent.make_offer.confirm",
    }
    assert all(row["actor_type"] == "agent" for row in rows)
    assert all(row["on_behalf_of_user_id"] == user_id(DIRECTOR) for row in rows)
    confirm_rows = [row for row in rows if row["action"] == "agent.make_offer.confirm"]
    assert confirm_rows
    assert all(
        row["after_state"]["document_hash"] == result["document"]["sha256"] for row in confirm_rows
    )
    assert all(row["after_state"]["tool"] == "make_offer" for row in rows)


def test_make_offer_preview_validation_and_no_side_effects(
    seeded: MigratedDb, tmp_path: Path
) -> None:
    grant_agent_administrator(seeded.engine)
    with agent_client(seeded, tmp_path) as client:
        owner_csrf = login(client, OWNER)
        token = issue_token(
            client, owner_csrf, user=DIRECTOR, scopes=["hr"], key="make-offer-validation"
        )
        raw = str(token["token"])
        invalid_probation = call_tool(
            client, raw, {**ARGUMENTS, "probation_months": 7}, dry_run=True
        )
        assert invalid_probation.status_code == 422
        assert invalid_probation.json()["code"] == "validation_failed"

        with seeded.engine.begin() as connection:
            connection.execute(
                text("UPDATE requisitions SET closed_at = now() WHERE id = :id"),
                {"id": REQUISITION_ID},
            )
        closed = call_tool(client, raw, ARGUMENTS, dry_run=True)
        assert closed.status_code == 409
        assert closed.json()["code"] == "state_conflict"


def test_make_offer_two_phase_errors_and_scope_denials(seeded: MigratedDb, tmp_path: Path) -> None:
    grant_agent_administrator(seeded.engine)
    with agent_client(seeded, tmp_path) as client:
        owner_csrf = login(client, OWNER)
        director = issue_token(
            client, owner_csrf, user=DIRECTOR, scopes=["hr"], key="make-offer-two-phase"
        )
        raw = str(director["token"])
        missing = call_tool(client, raw, ARGUMENTS, dry_run=False, key="make-offer-missing-token")
        assert missing.status_code == 428
        assert missing.json()["code"] == "two_phase_required"

        preview = call_tool(client, raw, ARGUMENTS, dry_run=True).json()
        mismatch = call_tool(
            client,
            raw,
            ARGUMENTS,
            dry_run=False,
            key="make-offer-mismatch-0001",
            preview_hash="sha256:" + "0" * 64,
            preview=preview,
        )
        assert mismatch.status_code == 409
        assert mismatch.json()["code"] == "preview_mismatch"

        stale_preview = call_tool(client, raw, ARGUMENTS, dry_run=True).json()
        with seeded.engine.begin() as connection:
            connection.execute(
                text("UPDATE candidates SET status = 'interview' WHERE id = :id"),
                {"id": CANDIDATE_ID},
            )
        stale = call_tool(
            client,
            raw,
            ARGUMENTS,
            dry_run=False,
            key="make-offer-stale-0001",
            preview=stale_preview,
        )
        assert stale.status_code == 409
        assert stale.json()["code"] == "preview_stale"

        employee = issue_token(
            client, owner_csrf, user=EMPLOYEE, scopes=["employee"], key="make-offer-employee"
        )
        employee_denied = call_tool(client, str(employee["token"]), ARGUMENTS, dry_run=True)
        assert employee_denied.status_code == 403
        assert employee_denied.json()["code"] == "scope_insufficient"

        candidate = issue_token(
            client,
            owner_csrf,
            user=EMPLOYEE,
            scopes=["candidate_token"],
            key="make-offer-candidate",
        )
        candidate_denied = call_tool(client, str(candidate["token"]), ARGUMENTS, dry_run=True)
        assert candidate_denied.status_code == 403

    with seeded.engine.begin() as connection:
        connection.execute(
            text(
                "DELETE FROM delegation_rules WHERE delegate_user_id = :director "
                "AND delegator_user_id = :hr"
            ),
            {"director": user_id(DIRECTOR), "hr": user_id(2)},
        )
    with agent_client(seeded, tmp_path) as client:
        owner_csrf = login(client, OWNER)
        director = issue_token(
            client, owner_csrf, user=DIRECTOR, scopes=["hr"], key="make-offer-no-delegation"
        )
        denied = call_tool(client, str(director["token"]), ARGUMENTS, dry_run=True)
    assert denied.status_code == 403


def test_make_offer_is_rate_limited(seeded: MigratedDb, tmp_path: Path) -> None:
    grant_agent_administrator(seeded.engine)
    with agent_client(seeded, tmp_path) as client:
        owner_csrf = login(client, OWNER)
        token = issue_token(client, owner_csrf, user=DIRECTOR, scopes=["hr"], key="make-offer-rate")
        raw = str(token["token"])
        responses = [call_tool(client, raw, ARGUMENTS, dry_run=True) for _ in range(20)]
        limited = call_tool(client, raw, ARGUMENTS, dry_run=True)
    assert all(response.status_code == 200 for response in responses)
    assert limited.status_code == 429
    assert limited.json()["code"] == "rate_limited"
    assert limited.headers["retry-after"]


def test_send_false_draft_still_generates_the_offer_document(
    seeded: MigratedDb, tmp_path: Path
) -> None:
    with agent_client(seeded, tmp_path) as client:
        documents = client.app.state.hiring_documents
    factory = SqlUnitOfWorkFactory(seeded.engine)
    result = CreateOffer(factory, clock=FixedClock(DEMO), documents=documents).execute(
        actor_user_id=user_id(DIRECTOR),
        candidate_id=CANDIDATE_ID,
        requisition_id=REQUISITION_ID,
        position_id=POSITION_ID,
        start_date=date(2026, 7, 6),
        salary=Decimal("15000"),
        currency="MDL",
        probation_months=3,
        work_schedule_id=SCHEDULE_ID,
        end_date=date(2027, 1, 6),
        expires_at=datetime(2026, 7, 1, 17, 0, tzinfo=LOCAL),
        send=False,
        locale="ro",
        idempotency_key="make-offer-draft-0001",
        request_hash="a" * 64,
        method="POST",
        path="/api/v1/hr/offers",
    )
    assert result.body["status"] == "draft"
    assert result.body["document"]["family"] == "offer"
    with factory() as uow:
        candidate = uow.candidates.get(CANDIDATE_ID)
    assert candidate is not None
    assert candidate.status.value == "decision"
