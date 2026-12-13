"""Materialise the seeded maternity order artifact (T10 seed reconciliation).

The seed inserts the `ORD-2026-0041` row for the AC-06 maternity absence but has no bytes on
disk. This command renders the real template, stores the bytes immutably and updates the row's
hash/storage metadata in one transaction. It is idempotent and safe to run after `make seed`.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Any

import sqlalchemy as sa
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from staffloop.application.documents.ports import RenderRequest
from staffloop.core.clock import Clock, SystemClock
from staffloop.domain.documents_notifications.document import DocumentFamily
from staffloop.infrastructure.db.engine import build_engine
from staffloop.infrastructure.db.tables.absences import absences
from staffloop.infrastructure.db.tables.documents import document_templates, documents
from staffloop.infrastructure.db.tables.identity_access import org_units, organizations, people
from staffloop.infrastructure.db.tables.people import employees, positions
from staffloop.infrastructure.documents.docx import DocxTemplateRenderer
from staffloop.infrastructure.documents.storage import LocalDocumentStorage
from staffloop.infrastructure.documents.templates import FileTemplateSource

DOC_NUMBER = "ORD-2026-0041"
LOCALE = "ro"


def materialize(
    engine: Engine,
    *,
    storage: LocalDocumentStorage,
    templates: FileTemplateSource,
    clock: Clock | None = None,
) -> bool:
    """Render and store the seeded row; return False when it is already present."""
    now = (clock or SystemClock()).now()
    with Session(engine) as session:
        row = (
            session.execute(sa.select(documents).where(documents.c.doc_number == DOC_NUMBER))
            .mappings()
            .one_or_none()
        )
        if row is None or storage.exists(str(row["storage_key"])):
            return False
        template = (
            session.execute(
                sa.select(document_templates).where(
                    document_templates.c.organization_id == row["organization_id"],
                    document_templates.c.family == "ordin",
                    document_templates.c.locale == LOCALE,
                    document_templates.c.is_active.is_(True),
                )
            )
            .mappings()
            .one_or_none()
        )
        if template is None:
            return False
        context = _context(session, row)
        rendered = DocxTemplateRenderer().render(
            RenderRequest(
                family=DocumentFamily.ORDIN,
                locale=LOCALE,
                doc_number=DOC_NUMBER,
                template=templates.get(str(template["storage_key"])),
                context=context,
                generated_at=now,
            )
        )
        key = f"documents/{row['organization_id']}/{now:%Y/%m}/{row['id']}/{rendered.sha256}.docx"
        storage.put_immutable(key, rendered.content)
        session.execute(
            sa.update(documents)
            .where(documents.c.id == row["id"])
            .values(
                doc_number=DOC_NUMBER,
                template_sha256=template["sha256"],
                storage_key=key,
                file_name=rendered.file_name,
                size_bytes=rendered.size_bytes,
                sha256=rendered.sha256,
                generated_at=now,
                updated_at=now,
            )
        )
        session.commit()
    return True


def _context(session: Session, row: Any) -> dict[str, Any]:
    employee = (
        session.execute(
            sa.select(
                employees.c.employee_no,
                people.c.first_name,
                people.c.last_name,
                people.c.middle_name,
                organizations.c.legal_name,
                organizations.c.idno,
                positions.c.title.label("position"),
                org_units.c.name.label("org_unit"),
            )
            .select_from(employees)
            .join(people, people.c.id == employees.c.person_id)
            .join(organizations, organizations.c.id == employees.c.organization_id)
            .join(org_units, org_units.c.id == employees.c.org_unit_id)
            .outerjoin(positions, positions.c.id == employees.c.position_id)
            .where(employees.c.id == row["employee_id"])
        )
        .mappings()
        .one()
    )
    absence = (
        session.execute(
            sa.select(absences.c.starts_on, absences.c.ends_on, absences.c.days_count)
            .where(
                absences.c.employee_id == row["employee_id"],
                absences.c.status == "active",
            )
            .order_by(absences.c.starts_on.desc())
            .limit(1)
        )
        .mappings()
        .one_or_none()
    )
    signer = _name(employee["last_name"], employee["first_name"], employee["middle_name"])
    context: dict[str, Any] = {
        "doc": {
            "date": _date(row["issued_on"]),
            "number": DOC_NUMBER,
            "locale": LOCALE,
            "template_version": int(row["template_version"]),
        },
        "org": {"legal_name": employee["legal_name"], "fiscal_code": employee["idno"]},
        "signature": {
            "employer": employee["legal_name"],
            "employee": signer,
            "date": _date(row["issued_on"]),
        },
        "order": {"number": DOC_NUMBER, "date": _date(row["issued_on"]), "type": "maternity"},
        "employee": {"full_name": signer, "employee_no": employee["employee_no"]},
        "position": {"title": employee["position"] or ""},
        "org_unit": {"name": employee["org_unit"]},
        "legal_basis": "art. 124",
        "leave": {
            "type": "",
            "start_date": "",
            "end_date": "",
            "days": "",
            "working_days": "",
            "balance_before": "",
            "balance_after": "",
            "request_no": "",
            "policy_version": "",
        },
        "termination": {
            "ground": "",
            "ground_article": "",
            "last_working_day": "",
            "notice_start": "",
            "notice_days": "",
            "unused_days": "",
            "compensation_amount": "",
            "access_revocation_date": "",
            "handover_owner": "",
        },
        "maternity": {
            "certificate_no": "—",
            "certificate_date": "",
            "start_date": _date(absence["starts_on"]) if absence else "",
            "end_date": _date(absence["ends_on"]) if absence else "",
            "calendar_days": str(int(absence["days_count"])) if absence else "",
            "basis": "art. 124",
        },
    }
    return context


def _date(value: date | None) -> str:
    return value.strftime("%d.%m.%Y") if value else ""


def _name(first: str, last: str, middle: str | None = None) -> str:
    return " ".join(part for part in (last, first, middle) if part)


def main() -> None:
    from staffloop.bootstrap.settings import get_settings

    engine = build_engine(get_settings().database_url)
    written = materialize(
        engine,
        storage=LocalDocumentStorage(Path("var")),
        templates=FileTemplateSource(Path.cwd()),
    )
    print(f"demo-document: {'written' if written else 'already present or template missing'}")


if __name__ == "__main__":
    main()
