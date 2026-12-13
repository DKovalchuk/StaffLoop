"""Hiring API integration: routing, CSRF/idempotency, RBAC and the offline CV boundary."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID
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

DEMO = datetime(2026, 6, 15, 9, 0, tzinfo=ZoneInfo("Europe/Chisinau"))
TECH_UNIT_ID = UUID("02000000-0000-4000-8000-000000000005")
POSITION_ID = UUID("03000000-0000-4000-8000-000000000014")
INTERVIEWER_EMPLOYEE_1 = UUID("06000000-0000-4000-8000-000000000004")
INTERVIEWER_EMPLOYEE_2 = UUID("06000000-0000-4000-8000-000000000005")


@pytest.fixture
def seeded(migrated_db: MigratedDb) -> MigratedDb:
    seed_all(migrated_db.engine)
    return migrated_db


def hiring_client(seeded: MigratedDb) -> TestClient:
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


def _requisition_payload() -> dict[str, object]:
    return {
        "title": "Backend Developer",
        "org_unit_id": str(TECH_UNIT_ID),
        "position_id": str(POSITION_ID),
        "headcount": 1,
        "term_type": "indefinite",
        "fte": 1.0,
        "salary_range": {
            "min": {"amount": "13000.00", "currency": "MDL"},
            "max": {"amount": "15500.00", "currency": "MDL"},
        },
        "target_start_date": "2026-07-06",
        "reason": "Replacement for a fixed-term role that ends in July",
        "hiring_manager_employee_id": str(INTERVIEWER_EMPLOYEE_1),
        "locale": "ru",
    }


def test_hiring_api_create_requisition_is_idempotent(seeded: MigratedDb) -> None:
    with hiring_client(seeded) as client:
        csrf = login(client, 1)
        created = client.post(
            "/api/v1/hr/requisitions",
            json=_requisition_payload(),
            headers=headers(csrf, "hiring-requisition-0001"),
        )
        assert created.status_code == 201, created.text
        assert created.json()["is_open"] is True
        assert created.json()["filled_count"] == 0

        replay = client.post(
            "/api/v1/hr/requisitions",
            json=_requisition_payload(),
            headers=headers(csrf, "hiring-requisition-0001"),
        )
        assert replay.status_code == 201
        assert replay.headers.get("Idempotency-Replayed") == "true"
        assert replay.json()["id"] == created.json()["id"]

        listing = client.get("/api/v1/hr/requisitions")
        assert listing.status_code == 200, listing.text
        assert any(item["id"] == created.json()["id"] for item in listing.json()["items"])


def test_hiring_api_requires_csrf_and_idempotency(seeded: MigratedDb) -> None:
    with hiring_client(seeded) as client:
        csrf = login(client, 1)
        no_csrf = client.post(
            "/api/v1/hr/requisitions",
            json=_requisition_payload(),
            headers={"Idempotency-Key": "hiring-requisition-0002"},
        )
        assert no_csrf.status_code == 403
        assert no_csrf.json()["code"] == "csrf_failed"

        no_key = client.post(
            "/api/v1/hr/requisitions",
            json=_requisition_payload(),
            headers={"X-CSRF-Token": csrf},
        )
        assert no_key.status_code == 400
        assert no_key.json()["code"] == "invalid_idempotency_key"

        # A candidate creation against an unknown requisition is a domain validation error.
        candidate = client.post(
            "/api/v1/hr/candidates",
            json={
                "requisition_id": "00000000-0000-4000-8000-000000000000",
                "first_name": "Elena",
                "last_name": "Rusu",
                "email": "elena.rusu@example.invalid",
                "source": "referral",
                "locale": "ro",
            },
            headers=headers(csrf, "hiring-candidate-0001"),
        )
        assert candidate.status_code == 422
        assert candidate.json()["code"] == "validation_failed"


def test_hiring_api_rbac_denies_employee_hiring_writes(seeded: MigratedDb) -> None:
    with hiring_client(seeded) as client:
        csrf = login(client, 3)  # employee
        denied = client.post(
            "/api/v1/hr/requisitions",
            json=_requisition_payload(),
            headers=headers(csrf, "hiring-requisition-0003"),
        )
        assert denied.status_code == 403
        assert denied.json()["code"] == "forbidden"


def test_hiring_api_candidate_cv_offline_and_force_llm(seeded: MigratedDb) -> None:
    with hiring_client(seeded) as client:
        csrf = login(client, 1)
        requisition = client.post(
            "/api/v1/hr/requisitions",
            json=_requisition_payload(),
            headers=headers(csrf, "hiring-requisition-0004"),
        )
        candidate = client.post(
            "/api/v1/hr/candidates",
            json={
                "requisition_id": requisition.json()["id"],
                "first_name": "Elena",
                "last_name": "Rusu",
                "email": "elena.rusu@example.invalid",
                "source": "referral",
                "locale": "ro",
                "profile": {
                    "summary": "Manual profile",
                    "skills": ["dossier preparation"],
                    "experience": [],
                    "education": [],
                    "languages": ["ro"],
                    "citations": [],
                    "requires_human_review": True,
                },
            },
            headers=headers(csrf, "hiring-candidate-0002"),
        )
        assert candidate.status_code == 201, candidate.text
        assert candidate.json()["status"] == "screening"
        candidate_id = candidate.json()["id"]

        degraded = client.post(
            f"/api/v1/hr/candidates/{candidate_id}/parse-cv",
            json={"advance_to_screening": False},
            headers=headers(csrf, "hiring-cv-0001"),
        )
        assert degraded.status_code == 200, degraded.text
        assert degraded.json()["degraded"] is True
        assert degraded.json()["model"] is None

        forced = client.post(
            f"/api/v1/hr/candidates/{candidate_id}/parse-cv",
            json={"force_llm": True},
            headers=headers(csrf, "hiring-cv-0002"),
        )
        assert forced.status_code == 503
        assert forced.json()["code"] == "ai_unavailable"


def test_hiring_api_interview_uses_engine_slots(seeded: MigratedDb) -> None:
    with hiring_client(seeded) as client:
        csrf = login(client, 1)
        requisition = client.post(
            "/api/v1/hr/requisitions",
            json=_requisition_payload(),
            headers=headers(csrf, "hiring-requisition-0005"),
        )
        candidate = client.post(
            "/api/v1/hr/candidates",
            json={
                "requisition_id": requisition.json()["id"],
                "first_name": "Elena",
                "last_name": "Rusu",
                "email": "elena.rusu@example.invalid",
                "source": "referral",
                "profile": {
                    "summary": "Manual profile",
                    "skills": ["dossier preparation"],
                    "experience": [],
                    "education": [],
                    "languages": ["ro"],
                    "citations": [],
                    "requires_human_review": True,
                },
            },
            headers=headers(csrf, "hiring-candidate-0003"),
        )
        slots = [
            {
                "start_at": f"2026-06-{day}T10:00:00+03:00",
                "end_at": f"2026-06-{day}T11:00:00+03:00",
                "timezone": "Europe/Chisinau",
            }
            for day in (22, 23, 24)
        ]
        interview = client.post(
            "/api/v1/hr/interviews",
            json={
                "candidate_id": candidate.json()["id"],
                "requisition_id": requisition.json()["id"],
                "interviewer_employee_ids": [
                    str(INTERVIEWER_EMPLOYEE_1),
                    str(INTERVIEWER_EMPLOYEE_2),
                ],
                "proposed_slots": slots,
                "selected_slot_index": 0,
                "duration_minutes": 60,
                "mode": "video",
                "locale": "ro",
            },
            headers=headers(csrf, "hiring-interview-0001"),
        )
        assert interview.status_code == 201, interview.text
        body = interview.json()
        assert len(body["proposed_slots"]) == 3
        assert body["scheduled_at"] == body["proposed_slots"][0]["start_at"]
        assert body["scorecards_submitted"] == 0
        assert body["blind"] is True

        # The assigned interviewer sees one candidate context; a non-interviewer does not.
        interviewer_csrf = login(client, 4)
        context = client.get(
            "/api/v1/hr/candidates",
            params={"interview_id": body["id"]},
            headers={"X-CSRF-Token": interviewer_csrf},
        )
        assert context.status_code == 200, context.text
        interview_context = context.json()["items"][0]["interview_context"]
        assert interview_context["blind"] is True
        assert interview_context["can_view_other_scorecard"] is False
        assert len(interview_context["criteria"]) == 5


def test_hiring_api_unknown_offer_token_is_401(seeded: MigratedDb) -> None:
    with hiring_client(seeded) as client:
        response = client.post(
            "/api/v1/offers/unknown-token-value-000000/accept",
            json={"full_name": "Elena Rusu", "consent": True, "locale": "ro"},
            headers={"Idempotency-Key": "offer-accept-0001"},
        )
        assert response.status_code == 401
        assert response.json()["code"] == "offer_token_invalid"
