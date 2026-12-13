"""Document-template persistence and the single-active-version rule (AC-11, SPEC/16 §2)."""

from __future__ import annotations

from datetime import datetime
from uuid import uuid4

import pytest
import sqlalchemy as sa

from staffloop.bootstrap.seed import seed_all
from staffloop.bootstrap.seed.personas import ORG_ID
from staffloop.core.clock import BUSINESS_TIMEZONE
from staffloop.domain.documents_notifications.document import (
    DocumentFamily,
    DocumentTemplate,
)
from staffloop.domain.shared.errors import ConcurrencyConflict
from staffloop.infrastructure.db.uow import SqlUnitOfWorkFactory
from tests.integration.support import MigratedDb

pytestmark = pytest.mark.integration

NOW = datetime(2026, 12, 13, 10, 0, tzinfo=BUSINESS_TIMEZONE)
LATER = datetime(2026, 12, 14, 10, 0, tzinfo=BUSINESS_TIMEZONE)
SHA = "a" * 64


@pytest.fixture
def seeded(migrated_db: MigratedDb) -> MigratedDb:
    seed_all(migrated_db.engine)
    return migrated_db


def make_template(
    *,
    version: int = 1,
    locale: str = "ro",
    family: DocumentFamily = DocumentFamily.OFFER,
) -> DocumentTemplate:
    return DocumentTemplate.register(
        id=uuid4(),
        organization_id=ORG_ID,
        family=family,
        locale=locale,
        template_version=version,
        storage_key=f"templates/documents/{family.value}/{locale}/v{version}.docx",
        file_name=f"{family.value}_{locale}_v{version}.docx",
        sha256=SHA,
        fields={"candidate.full_name": "string", "offer.salary": "money"},
        published_at=NOW,
        created_at=NOW,
        updated_at=NOW,
    )


def test_template_round_trip_and_active_lookup(seeded: MigratedDb) -> None:
    original = make_template()
    with SqlUnitOfWorkFactory(seeded.engine)() as uow:
        uow.document_templates.add(original)
        uow.commit()

    with SqlUnitOfWorkFactory(seeded.engine)() as uow:
        loaded = uow.document_templates.get(original.id)
        assert loaded is not None
        assert loaded.sha256 == SHA
        assert loaded.fields == original.fields
        active = uow.document_templates.active(
            organization_id=ORG_ID, family=DocumentFamily.OFFER, locale="ro"
        )
        assert active is not None
        assert active.id == original.id
        active_ids = {item.id for item in uow.document_templates.list_active(ORG_ID)}
        assert original.id in active_ids


def test_a_new_version_supersedes_the_old_one(seeded: MigratedDb) -> None:
    first = make_template(version=1)
    second = make_template(version=2)
    with SqlUnitOfWorkFactory(seeded.engine)() as uow:
        uow.document_templates.add(first)
        uow.commit()

    with SqlUnitOfWorkFactory(seeded.engine)() as uow:
        loaded = uow.document_templates.get(first.id)
        assert loaded is not None
        loaded.retire(now=LATER)
        uow.document_templates.save(loaded, expected_version=0)
        uow.document_templates.add(second)
        uow.commit()

    with SqlUnitOfWorkFactory(seeded.engine)() as uow:
        active = uow.document_templates.active(
            organization_id=ORG_ID, family=DocumentFamily.OFFER, locale="ro"
        )
        assert active is not None
        assert active.id == second.id
        assert active.template_version == 2
        old = uow.document_templates.get(first.id)
        assert old is not None
        assert old.is_active is False
        assert old.retired_at == LATER


def test_a_second_active_template_for_the_same_family_and_locale_is_rejected(
    seeded: MigratedDb,
) -> None:
    with SqlUnitOfWorkFactory(seeded.engine)() as uow:
        uow.document_templates.add(make_template(version=1))
        uow.commit()

    with pytest.raises(sa.exc.IntegrityError), SqlUnitOfWorkFactory(seeded.engine)() as uow:
        uow.document_templates.add(make_template(version=2))
        uow.commit()


def test_stale_template_save_is_a_concurrency_conflict(seeded: MigratedDb) -> None:
    original = make_template()
    with SqlUnitOfWorkFactory(seeded.engine)() as uow:
        uow.document_templates.add(original)
        uow.commit()

    with SqlUnitOfWorkFactory(seeded.engine)() as uow:
        loaded = uow.document_templates.get(original.id)
        assert loaded is not None
        with pytest.raises(ConcurrencyConflict):
            uow.document_templates.save(loaded, expected_version=5)
