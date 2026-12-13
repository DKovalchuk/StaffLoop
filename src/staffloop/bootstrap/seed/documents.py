"""Minimal document seed required by the HR maternity absence FK.

Only the maternity order and its template are seeded here; the full document catalogue is
owned by T10.
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from typing import Any
from uuid import UUID

CREATED_AT = datetime(2025, 12, 1, tzinfo=UTC)
MATERNITY_TEMPLATE_ID = UUID("20000000-0000-4000-8000-000000000008")
MATERNITY_DOCUMENT_ID = UUID("1f000000-0000-4000-8000-000000000001")
TEMPLATE_SHA256 = "572903e7c8f1616787654a78a06e0ed18d05788e4b556f5d1c1429bb21179e35"


def maternity_template_row(organization_id: UUID) -> dict[str, Any]:
    return {
        "id": MATERNITY_TEMPLATE_ID,
        "organization_id": organization_id,
        "family": "ordin",
        "locale": "ro",
        "template_version": 1,
        "storage_key": "templates/documents/ordin/ro/v1.docx",
        "file_name": "ordin_ro_v1.docx",
        "sha256": TEMPLATE_SHA256,
        "fields": {
            "required": [
                "employee_name",
                "order_type",
                "effective_from",
                "effective_to",
                "legal_basis",
                "issued_on",
            ]
        },
        "is_active": True,
        "published_at": datetime.fromisoformat("2026-01-10T10:00:00+02:00"),
        "retired_at": None,
        "created_at": CREATED_AT,
        "updated_at": CREATED_AT,
        "version": 0,
    }


def maternity_document_row(
    organization_id: UUID,
    *,
    employee_id: UUID,
    request_id: UUID,
    template_id: UUID,
) -> dict[str, Any]:
    return {
        "id": MATERNITY_DOCUMENT_ID,
        "organization_id": organization_id,
        "family": "ordin",
        "order_type": "maternity",
        "locale": "ro",
        "template_id": template_id,
        "template_version": 1,
        "template_sha256": TEMPLATE_SHA256,
        "status": "generated",
        "doc_number": "ORD-2026-0041",
        "issued_on": date(2026, 3, 31),
        "employee_id": employee_id,
        "request_id": request_id,
        "file_name": "ORD-2026-0041-ro.docx",
        "storage_key": "var/documents/2026/ORD-2026-0041-ro.docx",
        "mime_type": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "size_bytes": 48213,
        "sha256": "0273610eccb320884bbb950fe8b141a8065b5d4267103d46657e30efdd8b22b8",
        "generated_at": datetime.fromisoformat("2026-03-31T12:00:00+03:00"),
        "created_at": datetime.fromisoformat("2026-03-31T12:00:00+03:00"),
        "updated_at": datetime.fromisoformat("2026-03-31T12:00:00+03:00"),
        "version": 0,
    }
