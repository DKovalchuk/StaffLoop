"""Delegation aggregate persistence: mapper round-trip, listing, optimistic locking."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from staffloop.domain.identity_access.delegation import (
    DelegationReason,
    DelegationRule,
    DelegationScope,
)
from staffloop.domain.shared.errors import ConcurrencyConflict
from staffloop.infrastructure.db.repositories.delegation import SqlDelegationRepository
from tests.integration.support import MigratedDb

pytestmark = pytest.mark.integration

NOW = datetime(2026, 6, 15, 9, 0, tzinfo=UTC)
ORG = UUID("14000000-0000-4000-8000-000000000001")
HR = UUID("14000000-0000-4000-8000-000000000002")
DIRECTOR = UUID("14000000-0000-4000-8000-000000000003")


def seed_users(engine: object) -> None:
    with engine.begin() as connection:  # type: ignore[attr-defined]
        connection.execute(
            text(
                "INSERT INTO organizations (id, code, name, legal_name, country_code) "
                "VALUES (:org, 'ORG-DEL', 'StaffLoop', 'StaffLoop SRL', 'MD')"
            ),
            {"org": ORG},
        )
        for user_id in (HR, DIRECTOR):
            connection.execute(
                text(
                    "INSERT INTO people (id, organization_id, first_name, last_name) "
                    "VALUES (:id, :org, 'Test', 'User')"
                ),
                {"id": user_id, "org": ORG},
            )
            connection.execute(
                text(
                    "INSERT INTO users (id, organization_id, person_id, status) "
                    "VALUES (:id, :org, :person, 'active')"
                ),
                {"id": user_id, "org": ORG, "person": user_id},
            )


def make_rule() -> DelegationRule:
    return DelegationRule.create(
        delegation_id=uuid4(),
        organization_id=ORG,
        delegator_user_id=HR,
        delegate_user_id=DIRECTOR,
        scope=DelegationScope.ALL,
        reason_code=DelegationReason.MATERNITY_LEAVE,
        starts_at=NOW,
        ends_at=NOW + timedelta(days=30),
        created_by_user_id=DIRECTOR,
        now=NOW,
        reason="round-trip",
    )


def test_delegation_round_trip_listing_and_optimistic_lock(migrated_db: MigratedDb) -> None:
    seed_users(migrated_db.engine)
    rule = make_rule()

    with Session(migrated_db.engine) as session, session.begin():
        SqlDelegationRepository(session).add(rule)

    with Session(migrated_db.engine) as session:
        repository = SqlDelegationRepository(session)
        loaded = repository.get(rule.id)
        assert loaded is not None
        assert loaded.scope is DelegationScope.ALL
        assert loaded.reason_code is DelegationReason.MATERNITY_LEAVE
        assert loaded.reason == "round-trip"
        assert [item.id for item in repository.list_for_delegate(DIRECTOR)] == [rule.id]
        assert [item.id for item in repository.list_for_delegator(HR)] == [rule.id]
        loaded.revoke(at=NOW + timedelta(days=1))
        repository.save(loaded, expected_version=1)

    with Session(migrated_db.engine) as session:
        stale = SqlDelegationRepository(session).get(rule.id)
        assert stale is not None
        stale.revoke(at=NOW + timedelta(days=2))
        with pytest.raises(ConcurrencyConflict):
            SqlDelegationRepository(session).save(stale, expected_version=0)
