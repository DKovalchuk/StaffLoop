"""Hiring agent tools: schedule_interview and submit_scorecard."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from staffloop.bootstrap.app import create_app
from staffloop.bootstrap.seed import seed_all
from staffloop.bootstrap.seed.employment import employee_id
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

LOCAL = ZoneInfo("Europe/Chisinau")
DEMO = datetime(2026, 6, 15, 9, 0, tzinfo=LOCAL)
DEMO_UTC = datetime(2026, 6, 15, 6, 0, tzinfo=UTC)
OWNER = 14
DIRECTOR = 1
INTERVIEWER = 4
ADMIN_ROLE_ID = UUID("2c000000-0000-4000-8000-0000000000d1")
REQUISITION_ID = UUID("18000000-0000-4000-8000-000000000001")
SCREENING_CANDIDATE = UUID("19000000-0000-4000-8000-000000000002")
SEEDED_INTERVIEW = UUID("1a000000-0000-4000-8000-000000000001")
SEEDED_CANDIDATE = UUID("19000000-0000-4000-8000-000000000001")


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
                reason="hiring tool test administrator",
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
            "name": f"hiring-tool-{user}",
            "scopes": scopes,
            "ttl_hours": 8,
        },
        headers={"X-CSRF-Token": csrf, "Idempotency-Key": key},
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_schedule_interview_two_phase(seeded: MigratedDb) -> None:
    grant_agent_administrator(seeded.engine)
    with agent_client(seeded) as client:
        owner_csrf = login(client, OWNER)
        token = issue_token(
            client,
            owner_csrf,
            user=DIRECTOR,
            scopes=["employee", "manager", "director", "hr"],
            key="hiring-interview-token",
        )
        headers = {"Authorization": f"Bearer {token['token']}"}
        arguments = {
            "candidate_id": str(SCREENING_CANDIDATE),
            "requisition_id": str(REQUISITION_ID),
            "round": 1,
            "interviewer_employee_ids": [
                str(employee_id(4)),
                str(employee_id(5)),
            ],
            "proposed_slots": [
                {
                    "start_at": "2026-06-22T10:00:00+03:00",
                    "end_at": "2026-06-22T11:00:00+03:00",
                    "timezone": "Europe/Chisinau",
                },
                {
                    "start_at": "2026-06-23T10:00:00+03:00",
                    "end_at": "2026-06-23T11:00:00+03:00",
                    "timezone": "Europe/Chisinau",
                },
                {
                    "start_at": "2026-06-24T10:00:00+03:00",
                    "end_at": "2026-06-24T11:00:00+03:00",
                    "timezone": "Europe/Chisinau",
                },
            ],
            "duration_minutes": 60,
            "selected_slot_index": 0,
            "mode": "video",
        }
        dry = client.post(
            "/api/v1/agent/tools/schedule_interview",
            json={"arguments": arguments, "dry_run": True},
            headers=headers,
        )
        assert dry.status_code == 200, dry.text
        preview = dry.json()
        assert preview["status"] == "preview"
        assert len(preview["preview"]["proposed_slots"]) >= 1

        confirm = client.post(
            "/api/v1/agent/tools/schedule_interview",
            json={
                "arguments": arguments,
                "dry_run": False,
                "confirm_token": preview["confirm_token"],
                "preview_hash": preview["preview_hash"],
            },
            headers={**headers, "Idempotency-Key": "hiring-interview-confirm-0001"},
        )
        assert confirm.status_code == 200, confirm.text
        applied = confirm.json()
        assert applied["status"] == "applied"
        assert applied["result"]["interview_id"]
        assert applied["result"]["candidate_id"] == str(SCREENING_CANDIDATE)
        assert applied["result"]["mode"] == "video"


def test_submit_scorecard_for_the_assigned_interviewer(seeded: MigratedDb) -> None:
    grant_agent_administrator(seeded.engine)
    with agent_client(seeded) as client:
        owner_csrf = login(client, OWNER)
        token = issue_token(
            client,
            owner_csrf,
            user=INTERVIEWER,
            scopes=["employee", "manager", "interviewer"],
            key="hiring-scorecard-token",
        )
        headers = {"Authorization": f"Bearer {token['token']}"}
        arguments = {
            "interview_id": str(SEEDED_INTERVIEW),
            "candidate_id": str(SEEDED_CANDIDATE),
            "interviewer_user_id": str(user_id(INTERVIEWER)),
            "ratings": {
                "dossier_accuracy": 4,
                "client_communication": 4,
                "tooling": 3,
                "autonomy": 4,
                "problem_solving": 4,
            },
            "recommendation": "hire",
            "strengths": "Precise and calm with clients.",
            "concerns": None,
            "summary": "Strong dossier background; recommend a hire.",
        }
        dry = client.post(
            "/api/v1/agent/tools/submit_scorecard",
            json={"arguments": arguments, "dry_run": True},
            headers=headers,
        )
        assert dry.status_code == 200, dry.text
        preview = dry.json()
        assert preview["status"] == "preview"
        assert preview["preview"]["interviewer_employee_id"] == str(employee_id(INTERVIEWER))

        confirm = client.post(
            "/api/v1/agent/tools/submit_scorecard",
            json={
                "arguments": arguments,
                "dry_run": False,
                "confirm_token": preview["confirm_token"],
                "preview_hash": preview["preview_hash"],
            },
            headers={**headers, "Idempotency-Key": "hiring-scorecard-confirm-0001"},
        )
        assert confirm.status_code == 200, confirm.text
        applied = confirm.json()
        assert applied["status"] == "applied"
        assert applied["result"]["scorecard_id"]
        assert applied["result"]["locked"] is True
        assert applied["result"]["both_submitted"] is True
