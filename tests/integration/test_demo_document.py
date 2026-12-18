"""The seeded maternity order gets a real immutable artifact (T10 seed fix)."""

from __future__ import annotations

from datetime import datetime
from hashlib import sha256
from pathlib import Path

import pytest
from sqlalchemy import text

from staffloop.application.documents.dossier import BuildDossier
from staffloop.bootstrap.demo_document import DOC_NUMBER, materialize
from staffloop.bootstrap.documents_registry import ensure_document_templates
from staffloop.bootstrap.seed import seed_all
from staffloop.bootstrap.seed.personas import ORG_ID, user_id
from staffloop.core.clock import BUSINESS_TIMEZONE, FixedClock
from staffloop.infrastructure.db.uow import SqlUnitOfWorkFactory
from staffloop.infrastructure.documents.storage import LocalDocumentStorage
from staffloop.infrastructure.documents.templates import FileTemplateSource
from tests.integration.support import MigratedDb

pytestmark = pytest.mark.integration

ROOT = Path(__file__).resolve().parents[2]
MANIFEST = ROOT / "templates" / "documents" / "manifest.json"
NOW = datetime(2026, 12, 13, 10, 0, tzinfo=BUSINESS_TIMEZONE)


@pytest.fixture
def seeded(migrated_db: MigratedDb) -> MigratedDb:
    seed_all(migrated_db.engine)
    ensure_document_templates(
        migrated_db.engine, organization_id=ORG_ID, manifest=MANIFEST, now=NOW
    )
    return migrated_db


def test_the_seeded_order_artifact_is_materialised_once(seeded: MigratedDb, tmp_path: Path) -> None:
    storage = LocalDocumentStorage(tmp_path)
    templates = FileTemplateSource(ROOT)

    assert materialize(seeded.engine, storage=storage, templates=templates, clock=FixedClock(NOW))
    assert not materialize(
        seeded.engine, storage=storage, templates=templates, clock=FixedClock(NOW)
    )

    with seeded.engine.connect() as connection:
        row = connection.execute(
            text(
                "SELECT storage_key, sha256, size_bytes FROM documents WHERE doc_number = :number"
            ),
            {"number": DOC_NUMBER},
        ).one()
    assert row.storage_key.startswith("documents/")
    assert storage.get(row.storage_key)
    assert row.sha256 == sha256(storage.get(row.storage_key)).hexdigest()


def test_the_seeded_document_is_included_in_the_dossier(seeded: MigratedDb, tmp_path: Path) -> None:
    storage = LocalDocumentStorage(tmp_path)
    templates = FileTemplateSource(ROOT)
    assert materialize(seeded.engine, storage=storage, templates=templates, clock=FixedClock(NOW))

    with seeded.engine.connect() as connection:
        employee_id = connection.execute(
            text("SELECT employee_id FROM documents WHERE doc_number = :number"),
            {"number": DOC_NUMBER},
        ).scalar_one()
    archive = BuildDossier(
        SqlUnitOfWorkFactory(seeded.engine),  # type: ignore[arg-type]
        storage=storage,
        clock=FixedClock(NOW),
    ).execute(actor_user_id=user_id(1), actor_role="hr", employee_id=employee_id)

    assert archive.manifest_digest
