"""End-to-end document generation: template, number, render, storage, row, audit, event."""

from __future__ import annotations

import io
from datetime import datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest
import sqlalchemy as sa

from staffloop.application.documents.fields import DOCUMENT_FIELDS
from staffloop.application.documents.generation import GenerateDocument
from staffloop.application.ports.identity import ApplicationError
from staffloop.bootstrap.documents_registry import ensure_document_templates
from staffloop.bootstrap.seed import seed_all
from staffloop.bootstrap.seed.employment import employee_id
from staffloop.bootstrap.seed.personas import ORG_ID, user_id
from staffloop.core.clock import BUSINESS_TIMEZONE, FixedClock
from staffloop.domain.documents_notifications.document import DocumentFamily
from staffloop.infrastructure.db.tables.platform import events
from staffloop.infrastructure.db.uow import SqlUnitOfWorkFactory
from staffloop.infrastructure.documents.docx import DocxTemplateRenderer
from staffloop.infrastructure.documents.storage import LocalDocumentStorage
from staffloop.infrastructure.documents.templates import FileTemplateSource
from tests.integration.support import MigratedDb

pytestmark = pytest.mark.integration

ROOT = Path(__file__).resolve().parents[2]
MANIFEST = ROOT / "templates" / "documents" / "manifest.json"
NOW = datetime(2026, 12, 13, 10, 0, tzinfo=BUSINESS_TIMEZONE)
EMPLOYEE = employee_id(1)
ACTOR = user_id(1)


@pytest.fixture
def seeded(migrated_db: MigratedDb) -> MigratedDb:
    seed_all(migrated_db.engine)
    ensure_document_templates(
        migrated_db.engine, organization_id=ORG_ID, manifest=MANIFEST, now=NOW
    )
    return migrated_db


def _context(family: DocumentFamily) -> dict[str, Any]:
    context: dict[str, Any] = {
        "doc": {"date": "13.12.2026"},
        "org": {"legal_name": "Demo SRL", "fiscal_code": "1000000000001"},
        "signature": {"employer": "Demo SRL", "employee": "Ana Popescu", "date": "13.12.2026"},
    }
    for path in DOCUMENT_FIELDS[family]:
        if path.startswith(("doc.", "org.", "signature.")):
            continue
        target = context
        parts = path.split(".")
        for part in parts[:-1]:
            target = target.setdefault(part, {})
        target[parts[-1]] = "value"
    return context


def _generator(engine: object, tmp_path: Path) -> GenerateDocument:
    return GenerateDocument(
        SqlUnitOfWorkFactory(engine),  # type: ignore[arg-type]
        renderer=DocxTemplateRenderer(),
        storage=LocalDocumentStorage(tmp_path),
        templates=FileTemplateSource(ROOT),
        clock=FixedClock(NOW),
    )


def test_offer_document_is_generated_with_template_number_audit_and_event(
    seeded: MigratedDb, tmp_path: Path
) -> None:
    document = _generator(seeded.engine, tmp_path).execute(
        actor_user_id=ACTOR,
        organization_id=ORG_ID,
        family=DocumentFamily.OFFER,
        locale="ro",
        issued_on=NOW.date(),
        context=_context(DocumentFamily.OFFER),
        employee_id=EMPLOYEE,
    )

    assert document.doc_number == "OF-2026-0001"
    assert document.template_version == 1
    assert document.sha256
    stored = tmp_path / "documents" / document.storage_key.removeprefix("documents/")
    assert stored.read_bytes()
    with SqlUnitOfWorkFactory(seeded.engine)() as uow:
        assert uow.documents.get(document.id) is not None
        audit = uow.audit.read_all()
        assert any(entry.record.action == "document.generated" for entry in audit)
        rows = uow._session.execute(  # noqa: SLF001 - test inspects the event table
            sa.select(events).where(events.c.aggregate_id == document.id)
        ).all()
        assert [row.event_type for row in rows] == ["document.generated"]


def test_numbers_increase_and_ru_documents_carry_the_notice(
    seeded: MigratedDb, tmp_path: Path
) -> None:
    generator = _generator(seeded.engine, tmp_path)
    first = generator.execute(
        actor_user_id=ACTOR,
        organization_id=ORG_ID,
        family=DocumentFamily.CIM,
        locale="ru",
        issued_on=NOW.date(),
        context=_context(DocumentFamily.CIM),
        employee_id=EMPLOYEE,
    )
    second = generator.execute(
        actor_user_id=ACTOR,
        organization_id=ORG_ID,
        family=DocumentFamily.CIM,
        locale="ru",
        issued_on=NOW.date(),
        context=_context(DocumentFamily.CIM),
        employee_id=EMPLOYEE,
    )

    assert first.doc_number == "CIM-2026-0001"
    assert second.doc_number == "CIM-2026-0002"
    from docx import Document

    content = (tmp_path / first.storage_key).read_bytes()
    footer = "\n".join(
        paragraph.text for paragraph in Document(io.BytesIO(content)).sections[0].footer.paragraphs
    )
    assert "Перевод" in footer


def test_a_missing_active_template_is_a_typed_error(seeded: MigratedDb, tmp_path: Path) -> None:
    generator = _generator(seeded.engine, tmp_path)
    with pytest.raises(ApplicationError, match="document_template_not_found"):
        generator.execute(
            actor_user_id=ACTOR,
            organization_id=uuid4(),
            family=DocumentFamily.OFFER,
            locale="ro",
            issued_on=NOW.date(),
            context=_context(DocumentFamily.OFFER),
            employee_id=EMPLOYEE,
        )
