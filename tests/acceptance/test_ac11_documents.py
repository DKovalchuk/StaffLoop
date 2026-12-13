"""AC-11 acceptance: documents, immutable hashes, locales and the dossier manifest."""

from __future__ import annotations

import io
import json
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest
from docx import Document as Docx

from staffloop.application.documents.dossier import BuildDossier
from staffloop.application.documents.fields import DOCUMENT_FIELDS
from staffloop.application.documents.generation import GenerateDocument
from staffloop.bootstrap.documents_registry import ensure_document_templates
from staffloop.bootstrap.seed import seed_all
from staffloop.bootstrap.seed.employment import employee_id
from staffloop.bootstrap.seed.personas import ORG_ID, user_id
from staffloop.core.clock import BUSINESS_TIMEZONE, FixedClock
from staffloop.domain.documents_notifications.document import (
    TRANSLATION_NOTICE,
    DocumentFamily,
    OrderType,
)
from staffloop.infrastructure.db.uow import SqlUnitOfWorkFactory
from staffloop.infrastructure.documents.docx import DocxTemplateRenderer
from staffloop.infrastructure.documents.storage import LocalDocumentStorage
from staffloop.infrastructure.documents.templates import FileTemplateSource
from tests.integration.support import MigratedDb

pytestmark = pytest.mark.acceptance

ROOT = Path(__file__).resolve().parents[2]
MANIFEST = ROOT / "templates" / "documents" / "manifest.json"
NOW = datetime(2026, 12, 13, 10, 0, tzinfo=BUSINESS_TIMEZONE)
EMPLOYEE = employee_id(1)
ACTOR = user_id(1)
LOCALES = ("ro", "ru", "en")


@pytest.fixture
def seeded(migrated_db: MigratedDb) -> MigratedDb:
    seed_all(migrated_db.engine)
    ensure_document_templates(
        migrated_db.engine, organization_id=ORG_ID, manifest=MANIFEST, now=NOW
    )
    return migrated_db


def context(family: DocumentFamily) -> dict[str, Any]:
    value: dict[str, Any] = {
        "doc": {"date": "13.12.2026"},
        "org": {"legal_name": "Demo SRL", "fiscal_code": "1000000000001"},
        "signature": {"employer": "Demo SRL", "employee": "Ana Popescu", "date": "13.12.2026"},
    }
    for path in DOCUMENT_FIELDS[family]:
        if path.startswith(("doc.", "org.", "signature.")):
            continue
        target = value
        parts = path.split(".")
        for part in parts[:-1]:
            target = target.setdefault(part, {})
        target[parts[-1]] = "value"
    return value


def generator(engine: object, tmp_path: Path) -> GenerateDocument:
    return GenerateDocument(
        SqlUnitOfWorkFactory(engine),  # type: ignore[arg-type]
        renderer=DocxTemplateRenderer(),
        storage=LocalDocumentStorage(tmp_path),
        templates=FileTemplateSource(ROOT),
        clock=FixedClock(NOW),
    )


def test_ac11_all_families_and_locales_are_generated_with_version_and_hash(
    seeded: MigratedDb, tmp_path: Path
) -> None:
    generate = generator(seeded.engine, tmp_path)
    documents = []
    for family in DocumentFamily:
        for locale in LOCALES:
            document = generate.execute(
                actor_user_id=ACTOR,
                organization_id=ORG_ID,
                family=family,
                locale=locale,
                issued_on=NOW.date(),
                context=context(family),
                employee_id=EMPLOYEE,
                order_type=(OrderType.LEAVE if family is DocumentFamily.ORDIN else None),
            )
            print(family.value, locale, document.doc_number)
            documents.append(document)

    assert len(documents) == 12
    for document in documents:
        assert document.template_version == 1
        assert len(document.template_sha256) == 64
        assert len(document.sha256) == 64
        assert (tmp_path / document.storage_key).is_file()
    assert list((ROOT / "templates" / "documents").rglob("*.pdf")) == []


def test_ac11_translated_documents_carry_the_notice(seeded: MigratedDb, tmp_path: Path) -> None:
    generate = generator(seeded.engine, tmp_path)
    for locale in ("ru", "en"):
        document = generate.execute(
            actor_user_id=ACTOR,
            organization_id=ORG_ID,
            family=DocumentFamily.CIM,
            locale=locale,
            issued_on=NOW.date(),
            context=context(DocumentFamily.CIM),
            employee_id=EMPLOYEE,
        )
        footer = "\n".join(
            paragraph.text
            for paragraph in Docx(io.BytesIO((tmp_path / document.storage_key).read_bytes()))
            .sections[0]
            .footer.paragraphs
        )
        assert TRANSLATION_NOTICE[locale] in footer


def test_ac11_dossier_manifest_lists_the_generated_documents(
    seeded: MigratedDb, tmp_path: Path
) -> None:
    storage = LocalDocumentStorage(tmp_path)
    document = generator(seeded.engine, tmp_path).execute(
        actor_user_id=ACTOR,
        organization_id=ORG_ID,
        family=DocumentFamily.CIM,
        locale="ro",
        issued_on=NOW.date(),
        context=context(DocumentFamily.CIM),
        employee_id=EMPLOYEE,
    )

    dossier = BuildDossier(
        SqlUnitOfWorkFactory(seeded.engine),  # type: ignore[arg-type]
        storage=storage,
        clock=FixedClock(NOW),
    ).execute(actor_user_id=ACTOR, actor_role="director", employee_id=EMPLOYEE)

    with zipfile.ZipFile(io.BytesIO(dossier.content)) as archive:
        metadata = json.loads(archive.read("metadata.json"))
        assert archive.read(f"documents/cim_{document.doc_number}_ro.docx")
    assert [item["sha256"] for item in metadata["documents"]] == [document.sha256]
    assert metadata["audit"]["file"] == "audit.csv"
