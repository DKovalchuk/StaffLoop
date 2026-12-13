"""Authorized DOCX download (SPEC/16 §13, SPEC/04 documents)."""

from __future__ import annotations

from hashlib import sha256
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Request
from fastapi.responses import Response

from staffloop.application.ports.identity import ApplicationError
from staffloop.domain.documents_notifications.document import Document
from staffloop.interfaces.api.deps import CurrentSession, get_uow_factory

router = APIRouter(prefix="/api/v1", tags=["documents"])
_ALLOWED_ROLES = frozenset({"hr", "director"})


@router.get("/documents/{document_id}")
def document_download(
    document_id: UUID,
    request: Request,
    current: CurrentSession,
    uow_factory: Annotated[Any, Depends(get_uow_factory)],
) -> Response:
    """Stream one immutable DOCX after server-side authorization; 404 on any denial."""
    with uow_factory() as uow:
        document = uow.documents.get(document_id)
    profile = current.profile
    if (
        document is None
        or document.organization_id != profile.organization_id
        or not _can_read(document, employee_id=profile.employee_id, roles=set(profile.role_codes))
    ):
        raise ApplicationError("not_found", status=404)
    data = request.app.state.document_storage.get(document.storage_key)
    if sha256(data).hexdigest() != document.sha256:
        raise ApplicationError("document_integrity_failed", status=500)
    return Response(
        content=data,
        media_type=document.mime_type,
        headers={
            "Content-Disposition": f'attachment; filename="{document.file_name}"',
            "X-Content-Type-Options": "nosniff",
        },
    )


def _can_read(document: Document, *, employee_id: UUID | None, roles: set[str]) -> bool:
    if roles & _ALLOWED_ROLES:
        return True
    return employee_id is not None and document.employee_id == employee_id
