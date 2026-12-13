"""Document persistence and gap-free numbering (AC-11, SPEC/16 §3)."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import datetime
from uuid import UUID, uuid4

import pytest
import sqlalchemy as sa
from sqlalchemy.orm import Session

from staffloop.bootstrap.seed import seed_all
from staffloop.bootstrap.seed.employment import employee_id
from staffloop.bootstrap.seed.personas import ORG_ID
from staffloop.core.clock import BUSINESS_TIMEZONE
from staffloop.domain.documents_notifications.document import (
    Document,
    DocumentFamily,
    DocumentStatus,
)
from staffloop.domain.shared.errors import ConcurrencyConflict
from staffloop.infrastructure.db.tables.documents import document_templates
from staffloop.infrastructure.db.uow import SqlUnitOfWorkFactory
from tests.integration.support import MigratedDb

pytestmark = pytest.mark.integration

NOW = datetime(2026, 12, 13, 10, 0, tzinfo=BUSINESS_TIMEZONE)
SHA = "a" * 64
EMPLOYEE = employee_id(1)


@pytest.fixture
def seeded(migrated_db: MigratedDb) -> MigratedDb:
    seed_all(migrated_db.engine)
    return migrated_db


@pytest.fixture
def session(seeded: MigratedDb) -> Iterator[Session]:
    with Session(seeded.engine) as value:
        yield value


def add_template(engine: object, family: DocumentFamily = DocumentFamily.CIM) -> UUID:
    template_id = uuid4()
    with Session(engine) as value:  # type: ignore[arg-type]
        value.execute(
            sa.insert(document_templates).values(
                id=template_id,
                organization_id=ORG_ID,
                family=family.value,
                locale="ro",
                template_version=1,
                storage_key=f"templates/documents/{family.value}/ro/v1.docx",
                file_name=f"{family.value}_ro_v1.docx",
                sha256=SHA,
                fields={},
                is_active=True,
                published_at=NOW,
            )
        )
        value.commit()
    return template_id


def make_document(
    template_id: UUID,
    *,
    family: DocumentFamily = DocumentFamily.CIM,
    number: str = "CIM-2026-0001",
) -> Document:
    return Document.generate(
        id=uuid4(),
        organization_id=ORG_ID,
        family=family,
        locale="ro",
        template_id=template_id,
        template_version=1,
        template_sha256=SHA,
        doc_number=number,
        issued_on=NOW.date(),
        generated_at=NOW,
        created_at=NOW,
        updated_at=NOW,
        employee_id=EMPLOYEE,
        file_name=f"StaffLoop_{family.value.upper()}_{number}_ro.docx",
        storage_key=f"documents/{ORG_ID}/2026/12/{uuid4()}/{SHA}.docx",
        size_bytes=1024,
        sha256=SHA,
    )


def test_document_round_trip_and_employee_listing(seeded: MigratedDb) -> None:
    template_id = add_template(seeded.engine)
    original = make_document(template_id)

    with SqlUnitOfWorkFactory(seeded.engine)() as uow:
        uow.documents.add(original)
        uow.commit()

    with SqlUnitOfWorkFactory(seeded.engine)() as uow:
        loaded = uow.documents.get(original.id)
        assert loaded is not None
        assert loaded.family is DocumentFamily.CIM
        assert loaded.doc_number == "CIM-2026-0001"
        assert loaded.sha256 == SHA
        assert loaded.status is DocumentStatus.GENERATED
        assert loaded.has_events is False
        assert [item.id for item in uow.documents.list_for_employee(EMPLOYEE)] == [original.id]


def test_void_save_round_trip_and_stale_version(seeded: MigratedDb) -> None:
    template_id = add_template(seeded.engine)
    original = make_document(template_id)
    with SqlUnitOfWorkFactory(seeded.engine)() as uow:
        uow.documents.add(original)
        uow.commit()

    later = NOW.replace(day=14)
    with SqlUnitOfWorkFactory(seeded.engine)() as uow:
        loaded = uow.documents.get(original.id)
        assert loaded is not None
        loaded.void(reason="Reissued", now=later)
        uow.documents.save(loaded, expected_version=0)
        uow.commit()

    with SqlUnitOfWorkFactory(seeded.engine)() as uow:
        loaded = uow.documents.get(original.id)
        assert loaded is not None
        assert loaded.status is DocumentStatus.VOIDED
        assert loaded.voided_reason == "Reissued"
        assert loaded.version == 1
        with pytest.raises(ConcurrencyConflict):
            uow.documents.save(loaded, expected_version=0)


def test_numbering_is_sequential_per_organization_family_and_year(
    seeded: MigratedDb,
) -> None:
    template_id = add_template(seeded.engine)
    numbers: list[str] = []
    with SqlUnitOfWorkFactory(seeded.engine)() as uow:
        repository = uow.documents
        for _ in range(3):
            number = repository.next_number(
                organization_id=ORG_ID, family=DocumentFamily.CIM, year=2026
            )
            repository.add(make_document(template_id, number=number))
            numbers.append(number)
        uow.commit()

    assert numbers == ["CIM-2026-0001", "CIM-2026-0002", "CIM-2026-0003"]
    with SqlUnitOfWorkFactory(seeded.engine)() as uow:
        assert (
            uow.documents.next_number(organization_id=ORG_ID, family=DocumentFamily.CIM, year=2027)
            == "CIM-2027-0001"
        )
        assert (
            uow.documents.next_number(
                organization_id=ORG_ID, family=DocumentFamily.OFFER, year=2026
            )
            == "OF-2026-0001"
        )


def test_a_voided_document_still_consumes_its_number(seeded: MigratedDb) -> None:
    template_id = add_template(seeded.engine)
    with SqlUnitOfWorkFactory(seeded.engine)() as uow:
        first = make_document(template_id)
        uow.documents.add(first)
        loaded = uow.documents.get(first.id)
        assert loaded is not None
        loaded.void(reason="Reissued", now=NOW.replace(day=14))
        uow.documents.save(loaded, expected_version=0)
        uow.commit()

    with SqlUnitOfWorkFactory(seeded.engine)() as uow:
        assert (
            uow.documents.next_number(organization_id=ORG_ID, family=DocumentFamily.CIM, year=2026)
            == "CIM-2026-0002"
        )
