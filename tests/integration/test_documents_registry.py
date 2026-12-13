"""The manifest is loaded into the template registry idempotently (AC-11, SPEC/16 §2)."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID

import pytest
import sqlalchemy as sa
from sqlalchemy.orm import Session

from staffloop.bootstrap.documents_registry import ensure_document_templates
from staffloop.bootstrap.seed import seed_all
from staffloop.bootstrap.seed.personas import ORG_ID
from staffloop.infrastructure.db.tables.documents import document_templates
from tests.integration.support import MigratedDb

pytestmark = pytest.mark.integration

MANIFEST = Path(__file__).resolve().parents[2] / "templates" / "documents" / "manifest.json"
NOW = datetime(2026, 12, 13, 10, 0, tzinfo=UTC)


@pytest.fixture
def seeded(migrated_db: MigratedDb) -> MigratedDb:
    seed_all(migrated_db.engine)
    return migrated_db


def _rows(engine: object) -> list[dict[str, object]]:
    with Session(engine) as session:  # type: ignore[arg-type]
        return [
            dict(row)
            for row in session.execute(
                sa.select(document_templates).order_by(
                    document_templates.c.family, document_templates.c.locale
                )
            ).mappings()
        ]


def test_the_manifest_registers_all_twelve_templates(seeded: MigratedDb) -> None:
    written = ensure_document_templates(
        seeded.engine, organization_id=ORG_ID, manifest=MANIFEST, now=NOW
    )

    assert written == 12
    rows = _rows(seeded.engine)
    assert len(rows) == 12
    assert {(row["family"], row["locale"]) for row in rows} == {
        (family, locale)
        for family in ("offer", "cim", "ordin", "adeverinta")
        for locale in ("ro", "ru", "en")
    }
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))["templates"]
    by_key = {(entry["family"], entry["locale"]): entry for entry in manifest}
    for row in rows:
        entry = by_key[(row["family"], row["locale"])]
        assert row["sha256"] == entry["sha256"]
        assert row["fields"]["required"] == entry["fields"]["required"]
        assert row["is_active"] is True


def test_the_seeded_maternity_template_is_updated_in_place(seeded: MigratedDb) -> None:
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))["templates"]
    ordin_ro = next(
        entry for entry in manifest if entry["family"] == "ordin" and entry["locale"] == "ro"
    )

    ensure_document_templates(seeded.engine, organization_id=ORG_ID, manifest=MANIFEST, now=NOW)

    with Session(seeded.engine) as session:
        row = session.execute(
            sa.select(document_templates).where(
                document_templates.c.family == "ordin",
                document_templates.c.locale == "ro",
            )
        ).one()
    assert row.id == UUID("20000000-0000-4000-8000-000000000008")
    assert row.sha256 == ordin_ro["sha256"]
    assert row.fields["required"] == ordin_ro["fields"]["required"]


def test_a_second_run_is_idempotent(seeded: MigratedDb) -> None:
    ensure_document_templates(seeded.engine, organization_id=ORG_ID, manifest=MANIFEST, now=NOW)
    ensure_document_templates(seeded.engine, organization_id=ORG_ID, manifest=MANIFEST, now=NOW)

    assert len(_rows(seeded.engine)) == 12
