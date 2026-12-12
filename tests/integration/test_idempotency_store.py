"""Idempotency store: replay, payload mismatch, TTL reclaim, concurrent duplicate."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from staffloop.application.ports.platform import IdempotencyConflict
from staffloop.infrastructure.db.repositories.idempotency import SqlIdempotencyStore
from tests.integration.support import MigratedDb

pytestmark = pytest.mark.integration

NOW = datetime(2026, 6, 15, 9, 0, tzinfo=UTC)
ORG = UUID("15000000-0000-4000-8000-000000000001")
USER = UUID("15000000-0000-4000-8000-000000000002")
HASH = "a" * 64


def seed_user(engine: object) -> None:
    with engine.begin() as connection:  # type: ignore[attr-defined]
        connection.execute(
            text(
                "INSERT INTO organizations (id, code, name, legal_name, country_code) "
                "VALUES (:org, 'ORG-IDEM', 'StaffLoop', 'StaffLoop SRL', 'MD')"
            ),
            {"org": ORG},
        )
        connection.execute(
            text(
                "INSERT INTO people (id, organization_id, first_name, last_name) "
                "VALUES (:id, :org, 'Test', 'User')"
            ),
            {"id": USER, "org": ORG},
        )
        connection.execute(
            text(
                "INSERT INTO users (id, organization_id, person_id, status) "
                "VALUES (:id, :org, :person, 'active')"
            ),
            {"id": USER, "org": ORG, "person": USER},
        )


def begin(store: SqlIdempotencyStore, *, now: datetime = NOW, hash_value: str = HASH) -> object:
    return store.begin(
        organization_id=ORG,
        principal_id=USER,
        method="PUT",
        path="/api/v1/admin/roles/hr/permissions",
        key="idem-key-0001",
        request_hash=hash_value,
        now=now,
        ttl=timedelta(hours=24),
    )


def test_replay_and_payload_mismatch(migrated_db: MigratedDb) -> None:
    seed_user(migrated_db.engine)
    with Session(migrated_db.engine) as session, session.begin():
        store = SqlIdempotencyStore(session)
        assert begin(store) is None
        store.complete(
            principal_id=USER,
            key="idem-key-0001",
            response_status=200,
            response_body={"value": 1},
            now=NOW,
        )

    with Session(migrated_db.engine) as session:
        replay = begin(SqlIdempotencyStore(session))
    assert replay is not None
    assert replay.response_status == 200
    assert replay.response_body == {"value": 1}

    with Session(migrated_db.engine) as session, pytest.raises(IdempotencyConflict) as denied:
        begin(SqlIdempotencyStore(session), hash_value="b" * 64)
    assert denied.value.code == "idempotency_key_reused"


def test_expired_key_is_reclaimed_for_a_new_request(migrated_db: MigratedDb) -> None:
    seed_user(migrated_db.engine)
    with Session(migrated_db.engine) as session, session.begin():
        store = SqlIdempotencyStore(session)
        begin(store)
        store.complete(
            principal_id=USER,
            key="idem-key-0001",
            response_status=200,
            response_body={"value": 1},
            now=NOW,
        )

    with Session(migrated_db.engine) as session, session.begin():
        store = SqlIdempotencyStore(session)
        reclaimed = begin(store, now=NOW + timedelta(hours=25), hash_value="c" * 64)
        assert reclaimed is None
        store.complete(
            principal_id=USER,
            key="idem-key-0001",
            response_status=201,
            response_body={"value": 2},
            now=NOW + timedelta(hours=25),
        )

    with Session(migrated_db.engine) as session:
        replay = begin(
            SqlIdempotencyStore(session),
            now=NOW + timedelta(hours=25),
            hash_value="c" * 64,
        )
    assert replay is not None
    assert replay.response_status == 201
    assert replay.response_body == {"value": 2}


def test_a_committed_in_flight_claim_is_a_conflict(migrated_db: MigratedDb) -> None:
    seed_user(migrated_db.engine)
    with Session(migrated_db.engine) as session, session.begin():
        assert begin(SqlIdempotencyStore(session)) is None

    with Session(migrated_db.engine) as session, pytest.raises(IdempotencyConflict) as denied:
        begin(SqlIdempotencyStore(session))
    assert denied.value.code == "idempotency_in_progress"
