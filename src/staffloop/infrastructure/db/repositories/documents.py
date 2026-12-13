"""SQLAlchemy repository for generated documents and gap-free numbering.

``next_number`` takes a transaction-scoped advisory lock on
``(organization, family, year)`` and reads the highest committed/visible number. The caller
inserts the document with that number in the same transaction, so a rollback releases the
number and a committed document burns it (SPEC/16 §3). ``uq_documents_no`` is the backstop.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any, cast
from uuid import UUID

import sqlalchemy as sa
from sqlalchemy.engine import CursorResult
from sqlalchemy.orm import Session

from staffloop.domain.documents_notifications.document import (
    DOCUMENT_PREFIX,
    Document,
    DocumentFamily,
    DocumentTemplate,
    format_document_number,
)
from staffloop.domain.shared.errors import ConcurrencyConflict
from staffloop.infrastructure.db.mappers.documents import (
    document_template_to_domain,
    document_template_to_row,
    document_to_domain,
    document_to_row,
)
from staffloop.infrastructure.db.tables.documents import document_templates, documents


class SqlDocumentRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def add(self, document: Document) -> None:
        self._session.execute(sa.insert(documents).values(**document_to_row(document)))
        self._session.flush()

    def get(self, document_id: UUID) -> Document | None:
        row = self._session.execute(
            sa.select(documents).where(documents.c.id == document_id)
        ).one_or_none()
        return document_to_domain(row) if row is not None else None

    def list_for_employee(self, employee_id: UUID) -> tuple[Document, ...]:
        rows = self._session.execute(
            sa.select(documents)
            .where(documents.c.employee_id == employee_id)
            .order_by(documents.c.generated_at, documents.c.doc_number)
        ).all()
        return tuple(document_to_domain(row) for row in rows)

    def save(self, document: Document, *, expected_version: int) -> None:
        row = document_to_row(document)
        result = cast(
            "CursorResult[Any]",
            self._session.execute(
                sa.update(documents)
                .where(
                    documents.c.id == document.id,
                    documents.c.version == expected_version,
                )
                .values(**row)
            ),
        )
        if result.rowcount == 0:
            raise ConcurrencyConflict(
                "document.version.stale",
                details={"document_id": str(document.id)},
            )
        self._session.flush()

    def next_number(
        self,
        *,
        organization_id: UUID,
        family: DocumentFamily,
        year: int,
    ) -> str:
        prefix = DOCUMENT_PREFIX[family]
        lock_key = f"staffloop:document-number:{organization_id}:{family.value}:{year}"
        self._session.execute(
            sa.text("SELECT pg_advisory_xact_lock(hashtext(:key))"),
            {"key": lock_key},
        )
        numbers: Sequence[str] = (
            self._session.execute(
                sa.select(documents.c.doc_number).where(
                    documents.c.organization_id == organization_id,
                    documents.c.family == family.value,
                    documents.c.doc_number.like(f"{prefix}-{year:04d}-%"),
                )
            )
            .scalars()
            .all()
        )
        sequence = (
            max((int(number.rsplit("-", 1)[1]) for number in numbers if number), default=0) + 1
        )
        return format_document_number(family, year, sequence)


class SqlDocumentTemplateRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def add(self, template: DocumentTemplate) -> None:
        self._session.execute(
            sa.insert(document_templates).values(**document_template_to_row(template))
        )
        self._session.flush()

    def get(self, template_id: UUID) -> DocumentTemplate | None:
        row = self._session.execute(
            sa.select(document_templates).where(document_templates.c.id == template_id)
        ).one_or_none()
        return document_template_to_domain(row) if row is not None else None

    def active(
        self,
        *,
        organization_id: UUID,
        family: DocumentFamily,
        locale: str,
    ) -> DocumentTemplate | None:
        row = self._session.execute(
            sa.select(document_templates).where(
                document_templates.c.organization_id == organization_id,
                document_templates.c.family == family.value,
                document_templates.c.locale == locale,
                document_templates.c.is_active.is_(True),
            )
        ).one_or_none()
        return document_template_to_domain(row) if row is not None else None

    def list_active(self, organization_id: UUID) -> tuple[DocumentTemplate, ...]:
        rows = self._session.execute(
            sa.select(document_templates)
            .where(
                document_templates.c.organization_id == organization_id,
                document_templates.c.is_active.is_(True),
            )
            .order_by(
                document_templates.c.family,
                document_templates.c.locale,
                document_templates.c.template_version,
            )
        ).all()
        return tuple(document_template_to_domain(row) for row in rows)

    def save(self, template: DocumentTemplate, *, expected_version: int) -> None:
        row = document_template_to_row(template)
        result = cast(
            "CursorResult[Any]",
            self._session.execute(
                sa.update(document_templates)
                .where(
                    document_templates.c.id == template.id,
                    document_templates.c.version == expected_version,
                )
                .values(**row)
            ),
        )
        if result.rowcount == 0:
            raise ConcurrencyConflict(
                "document_template.version.stale",
                details={"template_id": str(template.id)},
            )
        self._session.flush()
