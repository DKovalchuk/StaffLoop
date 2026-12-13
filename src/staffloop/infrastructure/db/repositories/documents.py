"""SQLAlchemy repository for generated documents and gap-free numbering.

``next_number`` takes a transaction-scoped advisory lock on
``(organization, family, year)`` and reads the highest committed/visible number. The caller
inserts the document with that number in the same transaction, so a rollback releases the
number and a committed document burns it (SPEC/16 §3). ``uq_documents_no`` is the backstop.
"""

from __future__ import annotations

from typing import Any, cast
from uuid import UUID

import sqlalchemy as sa
from sqlalchemy.engine import CursorResult
from sqlalchemy.orm import Session

from staffloop.domain.documents_notifications.document import (
    DOCUMENT_PREFIX,
    Document,
    DocumentFamily,
    format_document_number,
)
from staffloop.domain.shared.errors import ConcurrencyConflict
from staffloop.infrastructure.db.mappers.documents import (
    document_to_domain,
    document_to_row,
)
from staffloop.infrastructure.db.tables.documents import documents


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
        highest: str | None = self._session.execute(
            sa.select(sa.func.max(documents.c.doc_number)).where(
                documents.c.organization_id == organization_id,
                documents.c.family == family.value,
                documents.c.doc_number.like(f"{prefix}-{year:04d}-%"),
            )
        ).scalar_one()
        sequence = int(str(highest).rsplit("-", 1)[1]) + 1 if highest else 1
        return format_document_number(family, year, sequence)
