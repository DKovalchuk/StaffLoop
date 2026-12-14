"""P13 document page (SPEC/05 §5.13): metadata, the DOCX field map as HTML and F-19.

The candidate reaches the offer letter through the one-time tokenized link; staff reach the
same page with their session. The body mirrors the frozen context the DOCX rendered, so the
page never promises content the file does not contain (SPEC/16 DOC-05).
"""

from __future__ import annotations

from hashlib import sha256
from typing import Annotated, Any, cast
from uuid import UUID

from fastapi import APIRouter, Query, Request
from fastapi.responses import HTMLResponse, Response

from staffloop.application.documents.hiring import offer_body_context
from staffloop.application.hiring.offers import authorize_offer_document_read
from staffloop.application.ports.identity import ApplicationError
from staffloop.domain.documents_notifications.document import (
    DocumentFamily,
    document_readable_by,
)
from staffloop.interfaces.web.layout import render_page
from staffloop.interfaces.web.pages import ClockDep, CurrentDep, UowDep, _ui

router = APIRouter(tags=["web"], include_in_schema=False)


def _body_rows(context: dict[str, Any]) -> list[dict[str, str]]:
    """Flatten the nested render context into labelled P13 rows."""
    rows: list[dict[str, str]] = []

    def walk(node: dict[str, Any], prefix: str = "") -> None:
        for key, value in node.items():
            path = f"{prefix}.{key}" if prefix else str(key)
            if isinstance(value, dict):
                walk(value, path)
            else:
                rows.append({"path": path, "value": "" if value is None else str(value)})

    walk(context)
    return rows


@router.get("/documents/{document_id}", response_class=HTMLResponse)
def document_page(
    document_id: UUID,
    request: Request,
    current: CurrentDep,
    clock: ClockDep,
    uow: UowDep,
    offer_token: Annotated[str | None, Query()] = None,
    format: Annotated[str | None, Query()] = None,
) -> Response:
    """Render P13 for one document; `?format=docx` streams the same immutable file."""
    ui = _ui(request, current)
    now = clock.now()
    with uow() as session:
        # The SQL unit of work carries the document repository; the shared application
        # protocol stays document-free to avoid a module cycle (same pattern as offers.py).
        document = cast(Any, session).documents.get(document_id)
        offer = None
        if offer_token is not None:
            offer = authorize_offer_document_read(
                session,
                document=document,
                token=offer_token,
                now=now,
                request_id=getattr(request.state, "request_id", None),
            )
            if offer is None:
                raise ApplicationError("not_found", status=404)
        else:
            if current is None or document is None:
                raise ApplicationError("not_found", status=404)
            profile = current.profile
            if document.organization_id != profile.organization_id or not document_readable_by(
                document,
                employee_id=profile.employee_id,
                roles=set(profile.role_codes),
            ):
                raise ApplicationError("not_found", status=404)
        if document is None:
            raise ApplicationError("not_found", status=404)

        if format == "docx":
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

        payload: dict[str, Any] | None = None
        if document.family is DocumentFamily.OFFER and document.offer_id is not None:
            payload = cast(Any, session).hiring_document_read.offer(document.offer_id)
        body_rows = (
            _body_rows(offer_body_context(payload, document=document))
            if payload is not None
            else []
        )
        subject = f"{payload['first_name']} {payload['last_name']}" if payload is not None else None
        accept: dict[str, str] | None = None
        if offer is not None and payload is not None:
            accept = {"full_name": subject or "", "status": offer.status.value}
        download_href = "/documents/" + str(document.id) + "?format=docx"
        if offer_token is not None:
            download_href += f"&offer_token={offer_token}"

    context: dict[str, Any] = {
        "document": {
            "id": str(document.id),
            "family": document.family.value,
            "locale": document.locale,
            "template_version": document.template_version,
            "sha256": document.sha256,
            "sha_short": document.sha256[:12],
            "doc_number": document.doc_number,
            "generated_at": document.generated_at.isoformat(),
            "status": document.status.value,
        },
        "subject": subject,
        "body_rows": body_rows,
        "download_href": download_href,
        "offer_token": offer_token or "",
        "accept": accept,
    }
    return render_page(
        request,
        ui,
        "pages/document.html",
        current=current,
        context=context,
    )


__all__ = ["router"]
