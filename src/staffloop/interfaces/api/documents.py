"""Authorized DOCX download (SPEC/16 §13, SPEC/04 documents)."""

from __future__ import annotations

from hashlib import sha256
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import Response

from staffloop.application.documents.export_download import DownloadPayrollExport
from staffloop.application.hiring.offers import authorize_offer_document_read
from staffloop.application.ports.identity import ApplicationError, AuthenticationFailed
from staffloop.domain.documents_notifications.document import document_readable_by
from staffloop.domain.documents_notifications.payroll import ExportKind
from staffloop.infrastructure.availability.calendars import load_holiday_calendar
from staffloop.interfaces.api.deps import (
    CurrentSession,
    OptionalSession,
    get_clock,
    get_uow_factory,
)

router = APIRouter(prefix="/api/v1", tags=["documents"])
_ALLOWED_ROLES = frozenset({"hr", "director"})


@router.get("/documents/{document_id}")
def document_download(
    document_id: UUID,
    request: Request,
    current: OptionalSession,
    uow_factory: Annotated[Any, Depends(get_uow_factory)],
    clock: Annotated[Any, Depends(get_clock)],
    offer_token: Annotated[str | None, Query()] = None,
) -> Response:
    """Stream one immutable DOCX after server-side authorization; 404 on any denial.

    With ``offer_token`` the read is the tokenized candidate path (SPEC/04 documents_read):
    a wrong, foreign or expired token answers 404 without an existence oracle and writes a
    ``read_access_sensitive`` audit row with ``public_token: true``.
    """
    with uow_factory() as uow:
        document = uow.documents.get(document_id)
        if offer_token is not None:
            offer = authorize_offer_document_read(
                uow,
                document=document,
                token=offer_token,
                now=clock.now(),
                request_id=getattr(request.state, "request_id", None),
            )
            if offer is None:
                raise ApplicationError("not_found", status=404)
        else:
            if current is None:
                raise AuthenticationFailed("authentication_required")
            profile = current.profile
            if (
                document is None
                or document.organization_id != profile.organization_id
                or not document_readable_by(
                    document,
                    employee_id=profile.employee_id,
                    roles=set(profile.role_codes),
                )
            ):
                raise ApplicationError("not_found", status=404)
        assert document is not None
        data = request.app.state.document_storage.get(document.storage_key)
    if sha256(data).hexdigest() != document.sha256:
        raise ApplicationError("document_integrity_failed", status=500)
    return Response(
        content=data,
        media_type=document.mime_type,
        headers={
            "Content-Disposition": f'attachment; filename="{document.file_name}"',
            "X-Content-Type-Options": "nosniff",
            "ETag": f'"{document.sha256}"',
            "X-Template-Version": str(document.template_version),
        },
    )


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
    uow_factory: Annotated[Any, Depends(get_uow_factory)],
    download_token: str | None = None,
) -> Response:
    """Stream a pontaj/borderou CSV by role or by a one-time export token."""
    profile = current.profile
    result = DownloadPayrollExport(
        uow_factory,
        clock=request.app.state.clock,
        tokens=request.app.state.export_tokens,
        builder=request.app.state.build_payroll_export,
        calendars=load_holiday_calendar,
    ).execute(
        organization_id=profile.organization_id,
        user_id=profile.user_id,
        actor_roles=profile.role_codes,
        actor_role=profile.primary_role_code,
        period=period,
        kind=ExportKind(kind),
        download_token=download_token,
        request_id=request.state.request_id,
        correlation_id=getattr(request.state, "correlation_id", None),
    )
    return Response(
        content=result.content,
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{result.file_name}"',
            "X-Export-SHA256": result.sha256,
            "X-Export-Row-Count": str(result.row_count),
            "X-Export-Id": str(result.export_id),
            "X-Content-Type-Options": "nosniff",
        },
    )
