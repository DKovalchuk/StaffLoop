"""Load the DOCX template manifest into `document_templates` (SPEC/16 §2).

The operation is an upsert by `(organization, family, locale, template_version)`: an existing
row (including the maternity `ordin`/`ro` row seeded for AC-06) keeps its id and is refreshed
with the manifest hash, storage key and field contract. It is safe to run on every demo seed.
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from uuid import NAMESPACE_URL, UUID, uuid5

import sqlalchemy as sa
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from staffloop.core.clock import SystemClock
from staffloop.infrastructure.db.engine import build_engine
from staffloop.infrastructure.db.tables.documents import document_templates
from staffloop.infrastructure.db.tables.identity_access import organizations

MANIFEST_PATH = Path(__file__).resolve().parents[3] / "templates" / "documents" / "manifest.json"


def template_row_id(organization_id: UUID, family: str, locale: str, template_version: int) -> UUID:
    """Deterministic id for a manifest row that does not exist yet."""
    return uuid5(
        NAMESPACE_URL,
        f"staffloop:document-template:{organization_id}:{family}:{locale}:{template_version}",
    )


def ensure_document_templates(
    engine: Engine,
    *,
    organization_id: UUID,
    manifest: Path = MANIFEST_PATH,
    now: datetime | None = None,
) -> int:
    """Upsert every manifest template; return the number of manifest entries."""
    entries = json.loads(manifest.read_text(encoding="utf-8"))["templates"]
    timestamp = now or SystemClock().now()
    with Session(engine) as session:
        for entry in entries:
            family = str(entry["family"])
            locale = str(entry["locale"])
            version = int(entry["template_version"])
            existing = session.execute(
                sa.select(document_templates.c.id).where(
                    document_templates.c.organization_id == organization_id,
                    document_templates.c.family == family,
                    document_templates.c.locale == locale,
                    document_templates.c.template_version == version,
                )
            ).scalar_one_or_none()
            values: dict[str, object] = {
                "storage_key": entry["storage_key"],
                "file_name": entry["file_name"],
                "sha256": entry["sha256"],
                "fields": {"required": list(entry["fields"]["required"])},
                "is_active": True,
                "updated_at": timestamp,
            }
            if existing is None:
                session.execute(
                    sa.insert(document_templates).values(
                        id=template_row_id(organization_id, family, locale, version),
                        organization_id=organization_id,
                        family=family,
                        locale=locale,
                        template_version=version,
                        published_at=timestamp,
                        created_at=timestamp,
                        version=0,
                        **values,
                    )
                )
            else:
                session.execute(
                    sa.update(document_templates)
                    .where(document_templates.c.id == existing)
                    .values(**values)
                )
        session.commit()
    return len(entries)


def main() -> None:
    """`make documents-seed`: load the manifest into the configured demo database."""
    from staffloop.bootstrap.settings import get_settings

    engine = build_engine(get_settings().database_url)
    with Session(engine) as session:
        organization_id: UUID = session.execute(sa.select(organizations.c.id).limit(1)).scalar_one()
    count = ensure_document_templates(engine, organization_id=organization_id)
    print(f"documents-seed: {count} templates registered")


if __name__ == "__main__":
    main()
