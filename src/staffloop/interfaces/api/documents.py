"""Authorized DOCX download (SPEC/16 §13, SPEC/04 documents)."""

from __future__ import annotations

from datetime import date
from hashlib import sha256
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Request
from fastapi.responses import Response

from staffloop.application.ports.identity import ApplicationError
from staffloop.domain.documents_notifications.document import Document
from staffloop.domain.documents_notifications.payroll import ExportKind
from staffloop.infrastructure.availability.calendars import load_holiday_calendar
from staffloop.interfaces.api.deps import CurrentSession, get_uow_factory

router = APIRouter(prefix="/api/v1", tags=["documents"])
_ALLOWED_ROLES = frozenset({"hr", "director"})
_EXPORT_ROLES = frozenset({"accountant", "director"})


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


@router.get("/employees/{employee_id}/dossier")
def employee_dossier(
    employee_id: UUID,
    request: Request,
    current: CurrentSession,
    format: Literal["zip"] = "zip",
    include_voided: bool = False,
) -> Response:
    """Build and stream the dossier ZIP for the employee or an HR/director reader."""
    profile = current.profile
    if not _can_read_employee(
        employee_id, own_employee_id=profile.employee_id, roles=profile.role_codes
    ):
        raise ApplicationError("not_found", status=404)
    archive = request.app.state.build_dossier.execute(
        actor_user_id=profile.user_id,
        actor_role=profile.primary_role_code,
        employee_id=employee_id,
        include_voided=include_voided,
    )
    return Response(
        content=archive.content,
        media_type="application/zip",
        headers={
            "Content-Disposition": f'attachment; filename="{archive.file_name}"',
            "X-Dossier-SHA256": archive.manifest_digest,
            "X-Content-Type-Options": "nosniff",
        },
    )


def _can_read_employee(
    target_id: UUID, *, own_employee_id: UUID | None, roles: tuple[str, ...]
) -> bool:
    if set(roles) & _ALLOWED_ROLES:
        return True
    return own_employee_id == target_id


@router.get("/exports/{kind}")
def payroll_export(
    kind: Literal["pontaj", "borderou"],
    period: str,
    request: Request,
    current: CurrentSession,
) -> Response:
    """Stream a pontaj/borderou CSV for an accountant (or the director)."""
    profile = current.profile
    if not set(profile.role_codes) & _EXPORT_ROLES:
        raise ApplicationError("not_found", status=404)
    try:
        year, month = (int(part) for part in period.split("-"))
        period_month = date(year, month, 1)
    except (ValueError, TypeError) as error:
        raise ApplicationError("validation_failed", status=422) from error
    today = request.app.state.clock.today()
    if period_month > date(today.year, today.month, 1):
        raise ApplicationError("period_in_future", status=422)
    export = request.app.state.build_payroll_export.execute(
        organization_id=profile.organization_id,
        period_month=period_month,
        kind=ExportKind(kind),
        calendar=load_holiday_calendar(year),
    )
    return Response(
        content=export.content,
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{export.file_name}"',
            "X-Export-SHA256": export.sha256,
            "X-Content-Type-Options": "nosniff",
        },
    )
