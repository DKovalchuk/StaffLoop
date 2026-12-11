"""Virtual clock reads the frozen demo instant."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from uuid import UUID

import pytest
from sqlalchemy import Engine, text, update
from sqlalchemy.orm import Session

from staffloop.domain.platform.demo import DEMO_STATE_ID
from staffloop.infrastructure.clock.virtual import ClockNotSeeded, VirtualClock
from staffloop.infrastructure.db.tables.platform import demo_state
from tests.integration.support import MigratedDb

pytestmark = pytest.mark.integration

ORG = UUID("10000000-0000-4000-8000-000000000020")
INSTANT = datetime(2026, 3, 2, 10, 15, tzinfo=UTC)


def seed_demo(engine: Engine, *, frozen: bool = True) -> None:
    with engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO organizations "
                "(id, code, name, legal_name, country_code) "
                "VALUES (:id, 'ORG-CLOCK', 'StaffLoop', 'StaffLoop SRL', 'MD')"
            ),
            {"id": ORG},
        )
        connection.execute(
            text(
                "INSERT INTO demo_state "
                "(id, organization_id, clock_instant, clock_frozen, seed_version) "
                "VALUES (:id, :org, :instant, :frozen, 'v1')"
            ),
            {"id": DEMO_STATE_ID, "org": ORG, "instant": INSTANT, "frozen": frozen},
        )


def test_frozen_instant_is_returned(migrated_db: MigratedDb) -> None:
    seed_demo(migrated_db.engine)
    clock = VirtualClock(lambda: Session(migrated_db.engine))

    assert clock.now() == INSTANT
    assert clock.today() == date(2026, 3, 2)


def test_unfrozen_clock_follows_system_time(migrated_db: MigratedDb) -> None:
    seed_demo(migrated_db.engine, frozen=False)
    clock = VirtualClock(lambda: Session(migrated_db.engine))

    assert abs(clock.now() - datetime.now(UTC)) < timedelta(seconds=10)


def test_missing_demo_state_fails_fast(migrated_db: MigratedDb) -> None:
    with migrated_db.engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO organizations "
                "(id, code, name, legal_name, country_code) "
                "VALUES (:id, 'ORG-CLOCK', 'StaffLoop', 'StaffLoop SRL', 'MD')"
            ),
            {"id": ORG},
        )
    clock = VirtualClock(lambda: Session(migrated_db.engine))

    with pytest.raises(ClockNotSeeded):
        clock.now()


def test_toggling_frozen_changes_the_reading(migrated_db: MigratedDb) -> None:
    seed_demo(migrated_db.engine)
    clock = VirtualClock(lambda: Session(migrated_db.engine))

    with migrated_db.engine.begin() as connection:
        connection.execute(
            update(demo_state).where(demo_state.c.id == DEMO_STATE_ID).values(clock_frozen=False)
        )

    assert clock.now() != INSTANT
