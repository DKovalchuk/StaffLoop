"""Dossier manifest, audit CSV and stable digest (AC-11, SPEC/16 §9)."""

from __future__ import annotations

import io
import json
import zipfile
from datetime import date, datetime
from hashlib import sha256
from typing import Any
from uuid import UUID, uuid4

import pytest

from staffloop.application.documents.dossier import BuildDossier
from staffloop.core.clock import BUSINESS_TIMEZONE, FixedClock
from staffloop.domain.documents_notifications.document import (
    Document,
    DocumentFamily,
)
from staffloop.domain.platform.audit import GENESIS_PREV_HASH, AuditEntry, AuditRecord

pytestmark = pytest.mark.unit

NOW = datetime(2026, 12, 13, 10, 0, tzinfo=BUSINESS_TIMEZONE)
ORG = UUID("01000000-0000-4000-8000-000000000001")
EMPLOYEE = UUID("06000000-0000-4000-8000-000000000001")
TEMPLATE = UUID("20000000-0000-4000-8000-000000000001")
DATA = b"docx-bytes"
SHA = sha256(DATA).hexdigest()


def document(number: str = "CIM-2026-0001", **overrides: object) -> Document:
    values: dict[str, Any] = {
        "id": uuid4(),
        "organization_id": ORG,
        "family": DocumentFamily.CIM,
        "locale": "ro",
        "template_id": TEMPLATE,
        "template_version": 1,
        "template_sha256": SHA,
        "doc_number": number,
        "issued_on": date(2026, 12, 13),
        "generated_at": NOW,
        "created_at": NOW,
        "updated_at": NOW,
        "file_name": f"StaffLoop_CIM_{number}_ro.docx",
        "storage_key": f"documents/x/{uuid4()}.docx",
        "size_bytes": 123,
        "sha256": SHA,
        "employee_id": EMPLOYEE,
    }
    values.update(overrides)
    return Document.generate(**values)  # type: ignore[arg-type]


class Storage:
    def __init__(self, documents: list[Document]) -> None:
        self.files = {doc.storage_key: DATA for doc in documents}

    def get(self, key: str) -> bytes:
        return self.files[key]


class Uow:
    def __init__(self, documents: list[Document], entries: tuple[AuditEntry, ...]) -> None:
        self.documents = self
        self.audit = self
        self.dossier_read = self
        self._documents = documents
        self._entries = entries

    def list_for_employee(self, employee_id: UUID) -> tuple[Document, ...]:
        return tuple(self._documents)

    def read_all(self) -> tuple[AuditEntry, ...]:
        return self._entries

    def employee(self, employee_id: UUID) -> dict[str, Any]:
        return {
            "employee_no": "E-0001",
            "full_name": "Popescu Ana",
            "idnp": "1000000000001",
            "hire_date": date(2025, 1, 10),
            "status": "active",
            "termination_date": None,
            "org_legal_name": "Demo SRL",
            "org_idno": "1000000000001",
            "absences_count": 2,
        }

    def __enter__(self) -> Uow:
        return self

    def __exit__(self, *args: object) -> None:
        return None


def entry(doc: Document) -> AuditEntry:
    record = AuditRecord(
        organization_id=ORG,
        action="document.generated",
        entity_type="document",
        actor_type="user",
        occurred_at=NOW,
        entity_id=doc.id,
        actor_user_id=uuid4(),
        actor_role="director",
    )
    return AuditEntry.seal(record, chain_seq=1, prev_hash=GENESIS_PREV_HASH)


def test_dossier_entries_metadata_and_digest() -> None:
    cim = document()
    offer = document("OF-2026-0001", family=DocumentFamily.OFFER)
    audit = entry(cim)
    uow = Uow([cim, offer], (audit,))
    storage = Storage([cim, offer])

    dossier = BuildDossier(lambda: uow, storage=storage, clock=FixedClock(NOW)).execute(
        actor_user_id=uuid4(), actor_role="director", employee_id=EMPLOYEE
    )

    with zipfile.ZipFile(io.BytesIO(dossier.content)) as archive:
        names = archive.namelist()
        metadata = json.loads(archive.read("metadata.json"))
        audit_csv = archive.read("audit.csv").decode("utf-8")
        assert archive.read("documents/offer_OF-2026-0001_ro.docx") == DATA

    assert names[:2] == ["metadata.json", "audit.csv"]
    assert metadata["audit"]["last_hash"] == audit.entry_hash
    assert audit_csv.startswith("seq,occurred_at,actor_id,actor_role,action,entity_type,")
