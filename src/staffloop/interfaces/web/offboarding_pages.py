"""HTML routes for the offboarding board and task completion (T09 P09)."""

from __future__ import annotations

import hmac
import re
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response

from staffloop.application.identity.authenticate import SessionContext
from staffloop.application.offboarding import (
    CompleteOffboardingTask,
    ReadOffboardingBoard,
)
from staffloop.application.ports.identity import (
    ApplicationError,
    AuthenticationFailed,
)
from staffloop.domain.identity_access.access import AuthorizationDenied
from staffloop.domain.shared.errors import (
    ConcurrencyConflict,
    DomainError,
    InvalidTransition,
    InvariantViolation,
)
from staffloop.interfaces.api.deps import canonical_request_hash
from staffloop.interfaces.web.layout import render_page
from staffloop.interfaces.web.pages import ClockDep, RequiredDep, UowDep, _ui
from staffloop.interfaces.web.render import UiContext, render

router = APIRouter(tags=["web"], include_in_schema=False)

STATUSES = (
    "initiated",
    "notice_running",
    "handover",
    "settled",
    "terminated",
    "archived",
    "cancelled",
)
EVIDENCE_KINDS = ("note", "document", "signature")
_IDEMPOTENCY = re.compile(r"^[A-Za-z0-9._:-]{8,128}$")


def _csrf_ok(request: Request, current: SessionContext, token: str) -> bool:
    token = token or request.headers.get("X-CSRF-Token", "")
    if not token:
        return False
    codec: Any = request.app.state.tokens
    return hmac.compare_digest(codec.token_hash(token), current.session.csrf_hash)


def _status_for(exc: DomainError) -> int:
    if isinstance(exc, AuthorizationDenied):
        return int(getattr(exc, "status", 403))
    if isinstance(exc, InvariantViolation):
        return 422
    if isinstance(exc, ConcurrencyConflict | InvalidTransition):
        return 409
    return int(getattr(exc, "status", 422))


def _error_text(ui: UiContext, code: str) -> str:
    key = f"offboarding.error.{code}"
    return (
        ui.translator.t(key)
        if ui.translator.has(key)
        else ui.translator.t("errors.validation.detail")
    )


def _board_context(
    request: Request,
    ui: UiContext,
    current: SessionContext,
    *,
    status: str | None,
    case_id: UUID | None,
    task_error: str | None = None,
    open_task_id: str = "",
) -> dict[str, object]:
    board = ReadOffboardingBoard(
        request.app.state.uow_factory,
        clock=request.app.state.clock,
    ).execute(
        actor_user_id=current.profile.user_id,
        status=status,
        page_size=100,
    )
    raw_items = board["items"]
    items = raw_items if isinstance(raw_items, list) else []
    selected = None
    if case_id is not None:
        selected = next(
            (item for item in items if isinstance(item, dict) and item.get("id") == str(case_id)),
            None,
        )
        if selected is None:
            raise ApplicationError("not_found", status=404)
    return {
        "board": board,
        "items": items,
        "selected": selected,
        "status_filter": status or "",
        "status_options": STATUSES,
        "case_id": str(case_id) if case_id is not None else None,
        "task_error": task_error,
        "open_task_id": open_task_id,
        "now": request.app.state.clock.now(),
    }


def _render_board(
    request: Request,
    ui: UiContext,
    current: SessionContext,
    context: dict[str, object],
    *,
    status_code: int = 200,
) -> Response:
    if request.headers.get("HX-Request") == "true":
        return render(
            request,
            "partials/offboarding/content.html",
            _shell(request, ui, current, context),
            status_code=status_code,
        )
    return render_page(
        request,
        ui,
        "pages/offboarding.html",
        current=current,
        active="/hr/offboarding",
        context=context,
        status_code=status_code,
    )


def _shell(
    request: Request, ui: UiContext, current: SessionContext, context: dict[str, object]
) -> dict[str, object]:
    from staffloop.interfaces.web.layout import shell_context

    return shell_context(request, ui, current=current, active="/hr/offboarding", **context)


@router.get("/hr/offboarding", name="offboarding", response_class=HTMLResponse)
def offboarding_page(
    request: Request,
    current: RequiredDep,
    clock: ClockDep,
    uow: UowDep,
) -> Response:
    ui = _ui(request, current)
    status = request.query_params.get("status") or None
    if status is not None and status not in STATUSES:
        raise ApplicationError("validation_failed", status=422)
    raw_case = request.query_params.get("case_id")
    case_id: UUID | None = None
    if raw_case:
        try:
            case_id = UUID(raw_case)
        except ValueError:
            raise ApplicationError("validation_failed", status=422) from None
    return _render_board(
        request,
        ui,
        current,
        _board_context(request, ui, current, status=status, case_id=case_id),
    )


@router.post("/hr/offboarding/{case_id}/tasks/{task_id}/complete")
def complete_task(
    case_id: UUID,
    task_id: UUID,
    request: Request,
    current: RequiredDep,
    clock: ClockDep,
    uow: UowDep,
    evidence_kind: Annotated[str, Form()] = "",
    evidence_note: Annotated[str, Form()] = "",
    document_id: Annotated[str, Form()] = "",
    expected_version: Annotated[str, Form()] = "",
    csrf: Annotated[str, Form(alias="_csrf")] = "",
    idempotency_key: Annotated[str, Form(alias="_idempotency_key")] = "",
) -> Response:
    ui = _ui(request, current)
    if not _csrf_ok(request, current, csrf):
        raise AuthenticationFailed("csrf_failed", status=403)
    errors: list[str] = []
    if evidence_kind not in EVIDENCE_KINDS:
        errors.append("validation_failed")
    if evidence_kind == "note" and not evidence_note.strip():
        errors.append("validation_failed")
    if evidence_kind == "document" and not document_id.strip():
        errors.append("validation_failed")
    try:
        version = int(expected_version)
    except ValueError:
        version = -1
    if version < 0:
        errors.append("validation_failed")
    key = idempotency_key or request.headers.get("Idempotency-Key", "")
    if not _IDEMPOTENCY.match(key):
        errors.append("validation_failed")
    if errors:
        context = _board_context(
            request,
            ui,
            current,
            status=request.query_params.get("status") or None,
            case_id=case_id,
            task_error=ui.translator.t("errors.validation.detail"),
            open_task_id=str(task_id),
        )
        return _render_board(request, ui, current, context, status_code=422)
    document_uuid: UUID | None = None
    if document_id.strip():
        try:
            document_uuid = UUID(document_id)
        except ValueError:
            context = _board_context(
                request,
                ui,
                current,
                status=request.query_params.get("status") or None,
                case_id=case_id,
                task_error=ui.translator.t("errors.validation.detail"),
                open_task_id=str(task_id),
            )
            return _render_board(request, ui, current, context, status_code=422)
    body: dict[str, object] = {
        "evidence": {
            "kind": evidence_kind,
            "note": evidence_note or None,
            "document_id": document_id or None,
        },
        "expected_version": version,
    }
    try:
        CompleteOffboardingTask(
            request.app.state.uow_factory,
            clock=clock,
        ).execute(
            actor_user_id=current.profile.user_id,
            case_id=case_id,
            task_id=task_id,
            evidence_kind=evidence_kind,
            evidence_note=evidence_note or None,
            evidence_document_id=document_uuid,
            expected_version=version,
            idempotency_key=key,
            request_hash=canonical_request_hash("POST", request.url.path, body),
            method="POST",
            path=request.url.path,
            request_id=request.state.request_id,
        )
    except DomainError as exc:
        context = _board_context(
            request,
            ui,
            current,
            status=request.query_params.get("status") or None,
            case_id=case_id,
            task_error=_error_text(ui, exc.code),
            open_task_id=str(task_id),
        )
        return _render_board(request, ui, current, context, status_code=_status_for(exc))
    location = f"/hr/offboarding?case_id={case_id}&flash=offboarding_task_completed"
    if request.headers.get("HX-Request") == "true":
        return Response(status_code=204, headers={"HX-Redirect": location})
    return RedirectResponse(location, status_code=303)


__all__ = ["router"]
