"""Hiring API integration: routing, CSRF/idempotency, RBAC and the offline CV boundary."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from uuid import UUID
from zoneinfo import ZoneInfo

import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient

from staffloop.application.hiring.offers import CreateOffer
from staffloop.application.hiring.pipeline import SubmitScorecard
from staffloop.bootstrap.app import create_app
from staffloop.bootstrap.seed import hiring as hiring_seed
from staffloop.bootstrap.seed import seed_all
from staffloop.bootstrap.seed.personas import user_id
from staffloop.bootstrap.settings import Settings
from staffloop.core.clock import FixedClock
from staffloop.domain.hiring.candidate import Recommendation
from staffloop.infrastructure.db.tables.platform import events
from staffloop.infrastructure.db.uow import SqlUnitOfWorkFactory
from tests.integration.support import MigratedDb

pytestmark = pytest.mark.integration

DEMO = datetime(2026, 6, 15, 9, 0, tzinfo=ZoneInfo("Europe/Chisinau"))
TECH_UNIT_ID = UUID("02000000-0000-4000-8000-000000000005")
POSITION_ID = UUID("03000000-0000-4000-8000-000000000014")
INTERVIEWER_EMPLOYEE_1 = UUID("06000000-0000-4000-8000-000000000004")
INTERVIEWER_EMPLOYEE_2 = UUID("06000000-0000-4000-8000-000000000005")
INTERVIEWER_USER_1 = UUID("05000000-0000-4000-8000-000000000004")
WORK_SCHEDULE_ID = UUID("08000000-0000-4000-8000-000000000001")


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


def test_hiring_api_accept_records_decision_evidence(seeded: MigratedDb) -> None:
    """AC-01 hire evidence is the hash-chained audit pair plus domain events (D-55).

    Characterisation test: the T08 use case already wrote this evidence; T19 fixes the
    interpretation in the specification and pins it at the integration boundary.
    """
    uow_factory = SqlUnitOfWorkFactory(seeded.engine)
    clock = FixedClock(DEMO)
    candidate_id = hiring_seed.candidate_id(1)
    interview_id = hiring_seed.interview_id(1)

    # Given the seeded candidate in the interview stage with one blind scorecard, the second
    # interviewer closes the interview into decision; the pipeline does not reject.
    scorecard = SubmitScorecard(uow_factory, clock=clock).execute(
        actor_user_id=INTERVIEWER_USER_1,
        interview_id=interview_id,
        candidate_id=candidate_id,
        interviewer_user_id=INTERVIEWER_USER_1,
        recommendation=Recommendation.NO_HIRE,
        ratings={"dossier_accuracy": 3, "autonomy": 3},
        summary="Good dossier discipline; limited autonomy.",
        strengths=None,
        concerns="Needs close supervision.",
        idempotency_key="hire-evidence-scorecard-0001",
        request_hash="a" * 64,
        method="POST",
        path="/api/v1/hr/scorecards",
    )
    assert scorecard.body["dissent_detected"] is True

    offer = CreateOffer(uow_factory, clock=clock).execute(
        actor_user_id=user_id(1),
        candidate_id=candidate_id,
        requisition_id=hiring_seed.REQUISITION_ID,
        position_id=POSITION_ID,
        start_date=date(2026, 7, 6),
        salary=Decimal("15000"),
        currency="MDL",
        probation_months=3,
        work_schedule_id=WORK_SCHEDULE_ID,
        end_date=date(2027, 1, 6),
        expires_at=datetime(2026, 7, 1, 17, 0, tzinfo=ZoneInfo("Europe/Chisinau")),
        send=True,
        idempotency_key="hire-evidence-offer-0001",
        request_hash="b" * 64,
        method="POST",
        path="/api/v1/hr/offers",
    )
    offer_id = UUID(offer.body["id"])
    assert offer.token is not None

    # The API does not re-expose the raw token, so the offer is minted through the use case
    # and accepted through the public API endpoint.
    accept_path = f"/api/v1/offers/{offer.token}/accept"
    accept_payload = {"full_name": "Alexandru Ursu", "consent": True, "locale": "ro"}
    accept_headers = {"Idempotency-Key": "hire-evidence-accept-0001"}
    with hiring_client(seeded) as client:
        acceptance = client.post(accept_path, json=accept_payload, headers=accept_headers)
        assert acceptance.status_code == 201, acceptance.text
        accepted = acceptance.json()
        employee_id = UUID(accepted["employee"]["id"])
        contract_id = UUID(accepted["contract_id"])
        assert accepted["offer_status"] == "accepted"
        assert accepted["candidate_status"] == "hired"

        # Replaying the same acceptance must not append a second evidence pair.
        replay = client.post(accept_path, json=accept_payload, headers=accept_headers)
        assert replay.status_code == 201, replay.text
        assert replay.headers.get("Idempotency-Replayed") == "true"
        assert replay.json()["employee"]["id"] == str(employee_id)

    # The evidence pair is two append-only audit rows linked by the same hash chain. The
    # idempotent replay above has already run, so the pair must still be exactly one row each.
    with uow_factory() as uow:
        entries = uow.audit.read_all()
        chain = uow.audit.verify()
    assert chain.ok, chain.reason
    assert chain.checked == len(entries)

    offer_entries = [
        entry
        for entry in entries
        if entry.record.action == "offer.accept"
        and entry.record.entity_type == "offer"
        and entry.record.entity_id == offer_id
    ]
    hire_entries = [
        entry
        for entry in entries
        if entry.record.action == "hire.accepted"
        and entry.record.entity_type == "candidate"
        and entry.record.entity_id == candidate_id
    ]
    assert len(offer_entries) == 1
    assert len(hire_entries) == 1
    assert hire_entries[0].chain_seq == offer_entries[0].chain_seq + 1
    assert hire_entries[0].prev_hash == offer_entries[0].entry_hash
    evidence = offer_entries[0].record.after_state or {}
    assert evidence == hire_entries[0].record.after_state
    assert set(evidence) == {
        "offer_no",
        "candidate_id",
        "employee_id",
        "contract_id",
        "scorecards",
        "dissent_detected",
    }
    assert evidence["offer_no"] == offer.body["offer_no"]
    assert evidence["candidate_id"] == str(candidate_id)
    assert evidence["employee_id"] == str(employee_id)
    assert evidence["contract_id"] == str(contract_id)
    assert set(evidence["scorecards"]) == {"hire", "no_hire"}
    assert evidence["dissent_detected"] is True
    assert offer_entries[0].record.actor_type == "system"
    assert hire_entries[0].record.actor_type == "system"

    # Offer, candidate and employee domain events are published with the hire.
    with seeded.engine.connect() as connection:
        offer_events = set(
            connection.execute(
                sa.select(events.c.event_type).where(events.c.aggregate_id == offer_id)
            ).scalars()
        )
        candidate_events = set(
            connection.execute(
                sa.select(events.c.event_type).where(events.c.aggregate_id == candidate_id)
            ).scalars()
        )
        employee_events = set(
            connection.execute(
                sa.select(events.c.event_type).where(events.c.aggregate_id == employee_id)
            ).scalars()
        )
    assert offer_events == {"offer.created", "offer.sent", "offer.accepted"}
    assert {
        "candidate.offer_sent",
        "candidate.offer_accepted",
        "candidate.hired",
    } <= candidate_events
    assert employee_events == {"employee.hired"}
