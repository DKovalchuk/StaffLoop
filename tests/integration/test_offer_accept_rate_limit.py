"""Public offer acceptance rate limit (T14a, SPEC/04 x-rate-limits, SPEC/18 FI-03)."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from staffloop.application.hiring.offers import CreateOffer
from staffloop.bootstrap.app import create_app
from staffloop.bootstrap.seed import seed_all
from staffloop.bootstrap.seed.personas import user_id
from staffloop.bootstrap.settings import Settings
from staffloop.core.clock import BUSINESS_TIMEZONE, FixedClock
from staffloop.infrastructure.db.tables.hiring import candidates
from staffloop.infrastructure.db.uow import SqlUnitOfWorkFactory
from tests.integration.support import MigratedDb

pytestmark = pytest.mark.integration

NOW = datetime(2026, 6, 15, 9, 0, tzinfo=BUSINESS_TIMEZONE)
UNIT = UUID("02000000-0000-4000-8000-000000000003")
POSITION = UUID("03000000-0000-4000-8000-000000000004")
SCHEDULE = UUID("08000000-0000-4000-8000-000000000001")
HIRING_MANAGER = UUID("06000000-0000-4000-8000-000000000004")
IP_ONE = "198.51.100.10"
IP_TWO = "198.51.100.11"


@pytest.fixture
def seeded(migrated_db: MigratedDb) -> MigratedDb:
    seed_all(migrated_db.engine)
    return migrated_db


def _app(seeded: MigratedDb):
    settings = Settings(
        _env_file=None,
        app_env="test",
        secret_key="test-secret-key",
        database_url=seeded.engine.url.render_as_string(hide_password=False),
        demo_mode=True,
        offline=True,
    )
    app = create_app(settings)
    app.state.clock = FixedClock(NOW)
    return app


def _accept(client: TestClient, token: str, key: str):
    return client.post(
        f"/api/v1/offers/{token}/accept",
        json={"full_name": "Elena Rusu", "consent": True, "locale": "ro"},
        headers={"Idempotency-Key": key},
    )


def _audit_count(seeded: MigratedDb) -> int:
    with seeded.engine.connect() as connection:
        return connection.execute(sa.text("SELECT count(*) FROM audit_logs")).scalar_one()


def _create_offer(seeded: MigratedDb, csrf: str, client: TestClient):
    headers = {"X-CSRF-Token": csrf}
    requisition = client.post(
        "/api/v1/hr/requisitions",
        json={
            "title": "Backend Developer",
            "org_unit_id": str(UNIT),
            "position_id": str(POSITION),
            "headcount": 1,
            "term_type": "indefinite",
            "fte": 1.0,
            "salary_range": {
                "min": {"amount": "13000.00", "currency": "MDL"},
                "max": {"amount": "15500.00", "currency": "MDL"},
            },
            "target_start_date": "2026-07-06",
            "reason": "Rate limit integration setup",
            "hiring_manager_employee_id": str(HIRING_MANAGER),
            "locale": "ro",
        },
        headers={**headers, "Idempotency-Key": "offer-rate-requisition-0001"},
    )
    assert requisition.status_code == 201, requisition.text
    candidate = client.post(
        "/api/v1/hr/candidates",
        json={
            "requisition_id": requisition.json()["id"],
            "first_name": "Elena",
            "last_name": "Rusu",
            "email": "elena.rusu@example.invalid",
            "source": "referral",
            "locale": "ro",
        },
        headers={**headers, "Idempotency-Key": "offer-rate-candidate-0001"},
    )
    assert candidate.status_code == 201, candidate.text
    with Session(seeded.engine) as session, session.begin():
        session.execute(
            sa.update(candidates)
            .where(candidates.c.id == UUID(candidate.json()["id"]))
            .values(status="decision")
        )
    offer = CreateOffer(SqlUnitOfWorkFactory(seeded.engine), clock=FixedClock(NOW)).execute(
        actor_user_id=user_id(1),
        candidate_id=UUID(candidate.json()["id"]),
        requisition_id=UUID(requisition.json()["id"]),
        position_id=POSITION,
        start_date=date(2026, 7, 6),
        salary=Decimal("15000"),
        currency="MDL",
        probation_months=3,
        work_schedule_id=SCHEDULE,
        end_date=None,
        expires_at=datetime(2026, 7, 1, 17, 0, tzinfo=BUSINESS_TIMEZONE),
        send=True,
        idempotency_key="offer-rate-offer-0001",
        request_hash="a" * 64,
        method="POST",
        path="/api/v1/hr/offers",
    )
    assert offer.token is not None
    return offer.token


def test_eleventh_offer_accept_attempt_is_rate_limited_without_audit(
    seeded: MigratedDb,
) -> None:
    token = "bogus-offer-token-value"
    with TestClient(_app(seeded), client=(IP_ONE, 50000)) as client:
        before = _audit_count(seeded)
        for index in range(10):
            attempt = _accept(client, token, f"offer-rate-attempt-{index:04d}")
            assert attempt.status_code == 401
            assert attempt.json()["code"] == "offer_token_invalid"

        limited = _accept(client, token, "offer-rate-attempt-0011")

        assert limited.status_code == 429
        assert limited.json()["code"] == "rate_limited"
        assert int(limited.headers["Retry-After"]) >= 1
        assert _audit_count(seeded) == before


def test_offer_accept_limit_is_isolated_per_token_and_client_ip(
    seeded: MigratedDb,
) -> None:
    app = _app(seeded)
    token_a = "offer-token-alpha"
    token_b = "offer-token-beta"
    with (
        TestClient(app, client=(IP_ONE, 50000)) as first,
        TestClient(app, client=(IP_TWO, 50001)) as second,
    ):
        for index in range(10):
            assert _accept(first, token_a, f"offer-token-alpha-{index:04d}").status_code == 401

        # The token budget is exhausted for every IP.
        assert _accept(second, token_a, "offer-token-alpha-other-ip").status_code == 429
        # A different token from an IP with budget left is not token-limited.
        assert _accept(second, token_b, "offer-token-beta-other-ip").status_code == 401
        # The exhausted client IP blocks even a token whose own budget is intact.
        assert _accept(first, token_b, "offer-token-beta-same-ip").status_code == 429


def test_offer_accept_happy_path_and_replay_continue_to_work(seeded: MigratedDb) -> None:
    app = _app(seeded)
    with TestClient(app, client=(IP_ONE, 50000)) as client:
        login = client.post("/api/v1/auth/login", json={"mode": "demo", "user_id": str(user_id(1))})
        assert login.status_code == 200
        token = _create_offer(seeded, login.json()["csrf_token"], client)

    with TestClient(app, client=(IP_ONE, 50000)) as client:
        headers = {"Idempotency-Key": "offer-rate-happy-0001"}
        payload = {"full_name": "Elena Rusu", "consent": True, "locale": "ro"}
        accepted = client.post(f"/api/v1/offers/{token}/accept", json=payload, headers=headers)
        assert accepted.status_code == 201, accepted.text
        replay = client.post(f"/api/v1/offers/{token}/accept", json=payload, headers=headers)

        assert replay.status_code == 201
        assert replay.headers["Idempotency-Replayed"] == "true"
        assert replay.json()["employee"]["id"] == accepted.json()["employee"]["id"]
