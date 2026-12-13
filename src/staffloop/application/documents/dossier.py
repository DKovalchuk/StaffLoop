"""Build the employee dossier ZIP (SPEC/16_DOCUMENTS.md §9, AC-11).

The archive is generated on demand from immutable documents; only the manifest digest is
promised stable (the ZIP hash changes when a new document appears). No ZIP is stored in Tier-0.
"""

from __future__ import annotations

import csv
import io
import json
import zipfile
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from hashlib import sha256
from typing import Any, Protocol
from uuid import UUID

from staffloop.application.documents.storage import DocumentStorage
from staffloop.application.ports.identity import ApplicationError
from staffloop.application.ports.platform import AuditLog
from staffloop.core.clock import Clock
from staffloop.domain.documents_notifications.document import Document, DocumentStatus
from staffloop.domain.platform.audit import AuditEntry
from staffloop.domain.shared.errors import DomainError

AUDIT_HEADER = (
    "seq",
    "occurred_at",
    "actor_id",
    "actor_role",
    "action",
    "entity_type",
    "entity_id",
    "outcome",
    "trace_id",
    "prev_hash",
    "hash",
)
_OUTCOME = {"success": "ok", "denied": "denied", "error": "failed"}


class DossierUnitOfWork(Protocol):
    documents: Any
    audit: AuditLog
    dossier_read: Any

    def __enter__(self) -> DossierUnitOfWork: ...

    def __exit__(self, exc_type: object, exc: object, traceback: object) -> bool | None: ...


@dataclass(frozen=True, slots=True)
class DossierArchive:
    file_name: str
    content: bytes
    manifest_digest: str


class BuildDossier:
    def __init__(
        self,
        uow_factory: Callable[[], DossierUnitOfWork],
        *,
        storage: DocumentStorage,
        clock: Clock,
    ) -> None:
        self._uow_factory = uow_factory
        self._storage = storage
        self._clock = clock

    def execute(
        self,
        *,
        actor_user_id: UUID,
        actor_role: str | None,
        employee_id: UUID,
        include_voided: bool = False,
    ) -> DossierArchive:
        now = self._clock.now()
        with self._uow_factory() as uow:
            employee = uow.dossier_read.employee(employee_id)
            if employee is None:
                raise ApplicationError("not_found", status=404)
            documents = [
                item
                for item in uow.documents.list_for_employee(employee_id)
                if item.status is DocumentStatus.GENERATED
                or (include_voided and item.status is DocumentStatus.VOIDED)
            ]
            entries = _relevant_audit(uow.audit.read_all(), employee_id, documents)
            files = _read_files(self._storage, documents)
            metadata = _metadata(
                employee=employee,
                documents=documents,
                entries=entries,
                now=now,
                actor_user_id=actor_user_id,
                actor_role=actor_role,
            )
            metadata_bytes = json.dumps(
                metadata, indent=2, sort_keys=True, ensure_ascii=False
            ).encode("utf-8")
            audit_bytes = _audit_csv(entries)
            manifest_digest = _manifest_digest(metadata)
            content = _zip_bytes(metadata_bytes, audit_bytes, documents, files)
        return DossierArchive(
            file_name=f"StaffLoop_dossier_{employee['employee_no']}_{now:%Y%m%d}.zip",
            content=content,
            manifest_digest=manifest_digest,
        )


def _relevant_audit(
    entries: tuple[AuditEntry, ...], employee_id: UUID, documents: list[Document]
) -> list[AuditEntry]:
    ids = {employee_id, *(document.id for document in documents)}
    return [entry for entry in entries if entry.record.entity_id in ids]


def _read_files(storage: DocumentStorage, documents: list[Document]) -> dict[str, bytes]:
    files: dict[str, bytes] = {}
    for document in documents:
        try:
            data = storage.get(document.storage_key)
        except DomainError as error:
            raise ApplicationError("document_integrity_failed", status=500) from error
        if sha256(data).hexdigest() != document.sha256:
            raise ApplicationError("document_integrity_failed", status=500)
        files[_file_path(document)] = data
    return files


def _file_path(document: Document) -> str:
    return f"documents/{document.family.value}_{document.doc_number}_{document.locale}.docx"


def _metadata(
    *,
    employee: Mapping[str, Any],
    documents: list[Document],
    entries: list[AuditEntry],
    now: datetime,
    actor_user_id: UUID,
    actor_role: str | None,
) -> dict[str, Any]:
    ordered = sorted(documents, key=lambda item: (item.family.value, item.doc_number, item.locale))
    return {
        "manifest_version": "1.0",
        "generated_at": now.isoformat(),
        "generated_by": {"user_id": str(actor_user_id), "role": actor_role},
        "organization": {
            "legal_name": employee["org_legal_name"],
            "idno": employee["org_idno"],
        },
        "employee": {
            "employee_no": employee["employee_no"],
            "full_name": employee["full_name"],
            "idnp": employee["idnp"],
            "hire_date": employee["hire_date"].isoformat(),
            "status": employee["status"],
            "termination_date": (
                employee["termination_date"].isoformat()
                if employee.get("termination_date")
                else None
            ),
        },
        "counts": {
            "documents": len(ordered),
            "audit_entries": len(entries),
            "absences": employee.get("absences_count", 0),
        },
        "documents": [
            {
                "family": item.family.value,
                "doc_number": item.doc_number,
                "locale": item.locale,
                "template_id": str(item.template_id),
                "template_version": item.template_version,
                "template_sha256": item.template_sha256,
                "sha256": item.sha256,
                "size_bytes": item.size_bytes,
                "generated_at": item.generated_at.isoformat(),
                "status": item.status.value,
                "file": _file_path(item),
            }
            for item in ordered
        ],
        "audit": {
            "entries": len(entries),
            "file": "audit.csv",
            "first_hash": entries[0].entry_hash if entries else None,
            "last_hash": entries[-1].entry_hash if entries else None,
        },
        "disclaimer": "Synthetic demo data. No legal effect.",
    }


def _manifest_digest(metadata: Mapping[str, Any]) -> str:
    projection = {
        "manifest_version": metadata["manifest_version"],
        "organization": {"idno": metadata["organization"]["idno"]},
        "employee": {
            "employee_no": metadata["employee"]["employee_no"],
            "full_name": metadata["employee"]["full_name"],
        },
        "documents": [
            {
                "sha256": item["sha256"],
                "template_id": item["template_id"],
                "template_version": item["template_version"],
            }
            for item in metadata["documents"]
        ],
        "audit": {"last_hash": metadata["audit"]["last_hash"]},
    }
    return sha256(
        json.dumps(projection, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()


def _audit_csv(entries: list[AuditEntry]) -> bytes:
    output = io.StringIO(newline="")
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(AUDIT_HEADER)
    for entry in entries:
        record = entry.record
        writer.writerow(
            (
                entry.chain_seq,
                record.occurred_at.astimezone(UTC).isoformat(),
                record.actor_user_id or "",
                record.actor_role or "",
                record.action,
                record.entity_type,
                record.entity_id or "",
                _OUTCOME.get(record.outcome, record.outcome),
                record.trace_id or "",
                entry.prev_hash,
                entry.entry_hash,
            )
        )
    return output.getvalue().encode("utf-8")


def _zip_bytes(
    metadata: bytes,
    audit: bytes,
    documents: list[Document],
    files: Mapping[str, bytes],
) -> bytes:
    ordered = sorted(documents, key=lambda item: (item.family.value, item.doc_number, item.locale))
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        _write(archive, "metadata.json", metadata)
        _write(archive, "audit.csv", audit)
        for document in ordered:
            _write(archive, _file_path(document), files[_file_path(document)])
    return output.getvalue()


def _write(archive: zipfile.ZipFile, name: str, data: bytes) -> None:
    info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
    info.compress_type = zipfile.ZIP_DEFLATED
    info.external_attr = 0o644 << 16
    archive.writestr(info, data)
