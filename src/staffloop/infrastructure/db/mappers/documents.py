"""Explicit mappers for generated documents (SPEC/02 Document)."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from staffloop.domain.documents_notifications.document import (
    Document,
    DocumentFamily,
    DocumentStatus,
    OrderType,
)


def document_to_domain(row: Any) -> Document:
    """Rebuild the aggregate from a ``documents`` row without recording events."""
    return Document.reconstitute(
        id=row.id,
        version=row.version,
        organization_id=row.organization_id,
        family=DocumentFamily(row.family),
        locale=row.locale,
        template_id=row.template_id,
        template_version=row.template_version,
        template_sha256=row.template_sha256,
        doc_number=row.doc_number,
        issued_on=row.issued_on,
        generated_at=row.generated_at,
        created_at=row.created_at,
        updated_at=row.updated_at,
        file_name=row.file_name,
        storage_key=row.storage_key,
        size_bytes=row.size_bytes,
        sha256=row.sha256,
        status=DocumentStatus(row.status),
        order_type=OrderType(row.order_type) if row.order_type else None,
        employee_id=row.employee_id,
        candidate_id=row.candidate_id,
        offer_id=row.offer_id,
        request_id=row.request_id,
        offboarding_case_id=row.offboarding_case_id,
        mime_type=row.mime_type,
        voided_at=row.voided_at,
        voided_reason=row.voided_reason,
    )


def document_to_row(document: Document) -> Mapping[str, object]:
    """Project the aggregate onto the ``documents`` columns."""
    return {
        "id": document.id,
        "organization_id": document.organization_id,
        "family": document.family.value,
        "order_type": document.order_type.value if document.order_type else None,
        "locale": document.locale,
        "template_id": document.template_id,
        "template_version": document.template_version,
        "template_sha256": document.template_sha256,
        "status": document.status.value,
        "doc_number": document.doc_number,
        "issued_on": document.issued_on,
        "employee_id": document.employee_id,
        "candidate_id": document.candidate_id,
        "offer_id": document.offer_id,
        "request_id": document.request_id,
        "offboarding_case_id": document.offboarding_case_id,
        "file_name": document.file_name,
        "storage_key": document.storage_key,
        "mime_type": document.mime_type,
        "size_bytes": document.size_bytes,
        "sha256": document.sha256,
        "generated_at": document.generated_at,
        "voided_at": document.voided_at,
        "voided_reason": document.voided_reason,
        "created_at": document.created_at,
        "updated_at": document.updated_at,
        "version": document.version,
    }
