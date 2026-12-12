"""Hire-side provisioning: people are unique per organisation and email."""

from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

import pytest
import sqlalchemy as sa

from staffloop.infrastructure.db.repositories.hiring import SqlHireProvisioning
from staffloop.infrastructure.db.tables.identity_access import people
from tests.integration.support import MigratedDb

pytestmark = pytest.mark.integration

ORG_ID = "01000000-0000-4000-8000-000000000001"
NOW = datetime(2026, 6, 2, 10, 0, tzinfo=ZoneInfo("Europe/Chisinau"))


@pytest.fixture
def seeded(migrated_db: MigratedDb) -> MigratedDb:
    from staffloop.bootstrap.seed.runner import seed_all

    seed_all(migrated_db.engine)
    return migrated_db


def test_create_person_reuses_an_existing_email(seeded: MigratedDb) -> None:
    from uuid import UUID

    from sqlalchemy.orm import Session

    with Session(seeded.engine) as session:
        provisioning = SqlHireProvisioning(session)
        first = provisioning.create_person(
            organization_id=UUID(ORG_ID),
            first_name="Elena",
            last_name="Rusu",
            email="elena.rusu@example.invalid",
            phone=None,
            locale="ro",
            now=NOW,
        )
        session.commit()
    with Session(seeded.engine) as session:
        provisioning = SqlHireProvisioning(session)
        second = provisioning.create_person(
            organization_id=UUID(ORG_ID),
            first_name="Elena",
            last_name="Rusu",
            email="ELENA.RUSU@example.invalid",
            phone=None,
            locale="ro",
            now=NOW,
        )
        session.commit()
    assert second == first

    with seeded.engine.connect() as connection:
        count = connection.execute(
            sa.select(sa.func.count())
            .select_from(people)
            .where(sa.func.lower(people.c.email) == "elena.rusu@example.invalid")
        ).scalar_one()
    assert count == 1
