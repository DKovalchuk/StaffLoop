"""HTML routes for the manager inbox and decision form (T07 P05)."""

from __future__ import annotations

import hmac
import re
from typing import Annotated, Any
from uuid import NAMESPACE_URL, UUID, uuid4, uuid5

from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response

from staffloop.application.absences.queries import ListManagerInbox
from staffloop.application.absences.workflow import DecideRequest
from staffloop.application.identity.authenticate import SessionContext
from staffloop.application.ports.identity import ApplicationError, AuthenticationFailed
from staffloop.domain.identity_access.access import AuthorizationDenied
from staffloop.domain.shared.errors import DomainError
from staffloop.interfaces.api.deps import canonical_request_hash
from staffloop.interfaces.web.layout import render_page, shell_context
from staffloop.interfaces.web.pages import ClockDep, PoliciesDep, RequiredDep, UowDep, _ui
from staffloop.interfaces.web.render import UiContext, render
from staffloop.interfaces.web.request_pages import _status_for

router = APIRouter(tags=["web"], include_in_schema=False)

_IDEMPOTENCY = re.compile(r"^[A-Za-z0-9._:-]{8,128}$")
_FRAGMENTS = {
    "inbox.list": "partials/inbox/list.html",
    "inbox.item": "partials/inbox/item.html",
    "inbox.veto": "partials/inbox/veto.html",
}


def _csrf_ok(request: Request, current: SessionContext, token: str) -> bool:
    token = token or request.headers.get("X-CSRF-Token", "")
    if not token:
        return False
    codec: Any = request.app.state.tokens
    return hmac.compare_digest(codec.token_hash(token), current.session.csrf_hash)


def _shape_alternatives(item: dict[str, object], ui: UiContext) -> list[dict[str, object]]:
    raw = item.get("alternatives")
    alternatives = raw if isinstance(raw, list) else []
    shaped: list[dict[str, object]] = []
    for entry in alternatives:
        if not isinstance(entry, dict):
            continue
        raw_id = entry.get("alternative_id", "")
        shaped.append(
            {
                "id": str(uuid5(NAMESPACE_URL, f"staffloop:alternative:{raw_id}")),
                "rank": int(str(entry.get("rank", 1))),
                "start_on": entry.get("start_on"),
                "end_on": entry.get("end_on"),
                "days": entry.get("charged_amount"),
                "coverage_ok": float(str(entry.get("coverage_slack", 0) or 0)) >= 0,
                "coverage_slack": entry.get("coverage_slack"),
                "balance_after": entry.get("balance_impact"),
                "reason_code": entry.get("reason_code"),
                "reason_label": _reason_label(entry.get("reason_code"), ui),
            }
        )
    return shaped


def _reason_label(code: object, ui: UiContext) -> str:
    text = str(code or "")
    key = f"policy.reason.{text.lower()}"
    return ui.translator.t(key) if ui.translator.has(key) else text


def _inbox(request: Request, current: SessionContext, ui: UiContext) -> list[dict[str, object]]:
    items = ListManagerInbox(
        request.app.state.uow_factory,
        clock=request.app.state.clock,
        policies=request.app.state.policies,
    ).execute(actor_user_id=current.profile.user_id, request_id=request.state.request_id)
    shaped: list[dict[str, object]] = []
    for item in items:
        row = dict(item)
        request_data = row.get("request")
        if isinstance(request_data, dict):
            date_range = request_data.get("date_range")
            if isinstance(date_range, dict):
                request_data["starts_on"] = date_range.get("start_date")
                request_data["ends_on"] = date_range.get("end_date")
        row["alternatives"] = _shape_alternatives(row, ui)
        row["reason_label"] = _reason_label(row.get("reason_code"), ui)
        shaped.append(row)
    return shaped


def _counts(items: list[dict[str, object]]) -> dict[str, int]:
    pending = 0
    veto = 0
    delegated = 0
    for item in items:
        request = item.get("request")
        status = request.get("status") if isinstance(request, dict) else None
        if status in {"pending_manager", "pending_director"}:
            pending += 1
        if status == "auto_approved":
            veto += 1
        if item.get("delegated_from_name"):
            delegated += 1
    return {"pending": pending, "veto": veto, "delegated": delegated}


def _context(
    request: Request,
    ui: UiContext,
    current: SessionContext,
    *,
    fragment_id: str | None = None,
    decision_error: str | None = None,
    status: int = 200,
) -> dict[str, object]:
    items = _inbox(request, current, ui)
    if fragment_id is not None:
        selected = request.query_params.get("id")
        if selected:
            filtered: list[dict[str, object]] = []
            for item in items:
                request_data = item.get("request")
                if isinstance(request_data, dict) and request_data.get("id") == selected:
                    filtered.append(item)
            items = filtered
    return {
        "items": items,
        "counts": _counts(items),
        "fragment_id": fragment_id,
        "decision_error": decision_error,
        "form_status": status,
        "idempotency_key": str(uuid4()),
    }


@router.get("/manager/inbox", name="inbox", response_class=HTMLResponse)
def inbox_page(
    request: Request,
    current: RequiredDep,
    clock: ClockDep,
    uow: UowDep,
    policies: PoliciesDep,
) -> Response:
    if not {"manager", "director"} & set(current.profile.role_codes):
        raise AuthorizationDenied("forbidden", status=403)
    ui = _ui(request, current)
    fragment = request.query_params.get("fragment")
    if fragment is not None and fragment not in _FRAGMENTS:
        raise ApplicationError("unknown_fragment", status=422)
    context = _context(request, ui, current, fragment_id=fragment)
    if fragment is not None:
        return render(
            request,
            _FRAGMENTS[fragment],
            shell_context(request, ui, current=current, active="/manager/inbox", **context),
        )
    if request.headers.get("HX-Request") == "true":
        return render(
            request,
            "partials/inbox/list.html",
            shell_context(request, ui, current=current, active="/manager/inbox", **context),
        )
    return render_page(
        request,
        ui,
        "pages/inbox.html",
        current=current,
        active="/manager/inbox",
        context=context,
    )


@router.post("/manager/requests/{request_id}/decide")
def decide(
    request: Request,
    request_id: UUID,
    current: RequiredDep,
    clock: ClockDep,
    uow: UowDep,
    policies: PoliciesDep,
    decision: Annotated[str, Form()] = "",
    comment: Annotated[str, Form()] = "",
    alternative_id: Annotated[str, Form()] = "",
    expected_version: Annotated[str, Form()] = "0",
    csrf: Annotated[str, Form(alias="_csrf")] = "",
    idempotency_key: Annotated[str, Form(alias="_idempotency_key")] = "",
) -> Response:
    ui = _ui(request, current)
    if not _csrf_ok(request, current, csrf):
        raise AuthenticationFailed("csrf_failed", status=403)
    if decision not in {"approve", "reject", "veto"}:
        raise ApplicationError("validation_failed", status=422)
    if decision in {"reject", "veto"} and not comment.strip():
        raise ApplicationError("validation_failed", status=422)
    idempotency_key = idempotency_key or request.headers.get("Idempotency-Key", "")
    if not _IDEMPOTENCY.match(idempotency_key):
        raise ApplicationError("invalid_idempotency_key", status=400)
    try:
        version = int(expected_version)
    except ValueError:
        raise ApplicationError("validation_failed", status=422) from None
    body = {
        "decision": decision,
        "comment": comment or None,
        "alternative_id": alternative_id or None,
        "expected_version": version,
    }
    try:
        DecideRequest(
            uow,  # type: ignore[arg-type]
            clock=clock,
            policies=policies,
        ).execute(
            actor_user_id=current.profile.user_id,
            request_id=request_id,
            decision=decision,
            comment=comment or None,
            alternative_id=alternative_id or None,
            expected_version=version,
            idempotency_key=idempotency_key,
            request_hash=canonical_request_hash(
                "POST", f"/manager/requests/{request_id}/decide", body
            ),
            method="POST",
            path=f"/manager/requests/{request_id}/decide",
            request_id_header=request.state.request_id,
            correlation_id=request.state.correlation_id,
        )
    except DomainError as exc:
        context = _context(
            request,
            ui,
            current,
            decision_error=ui.translator.t("manager.decision.error"),
            status=_status_for(exc),
        )
        return render_page(
            request,
            ui,
            "pages/inbox.html",
            current=current,
            active="/manager/inbox",
            context=context,
            status_code=_status_for(exc),
        )
    location = "/manager/inbox?flash=request_decided"
    if request.headers.get("HX-Request") == "true":
        return Response(
            status_code=204,
            headers={"HX-Redirect": location, "HX-Trigger": '{"requests:changed":{}}'},
        )
    return RedirectResponse(
        location, status_code=303, headers={"HX-Trigger": '{"requests:changed":{}}'}
    )
