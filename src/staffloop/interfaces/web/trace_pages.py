"""Decision-trace viewer (T07 P15, AC-10 explainability centrepiece)."""

from __future__ import annotations

import json
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, Response

from staffloop.application.absences.pages import ReadRequestDetail
from staffloop.application.absences.queries import ReadRequestTrace
from staffloop.application.ports.identity import ApplicationError
from staffloop.interfaces.web.layout import render_page, shell_context
from staffloop.interfaces.web.pages import ClockDep, PoliciesDep, RequiredDep, UowDep, _ui
from staffloop.interfaces.web.render import UiContext, render

router = APIRouter(tags=["web"], include_in_schema=False)

_FRAGMENTS = {
    "trace.outcome": "partials/trace/outcome.html",
    "trace.facts": "partials/trace/facts.html",
    "trace.rules": "partials/trace/rules.html",
    "trace.effects": "partials/trace/effects.html",
}


def _reason_label(code: object, ui: UiContext) -> str:
    text = str(code or "")
    key = f"policy.reason.{text.lower()}"
    return ui.translator.t(key) if ui.translator.has(key) else text


def _context(request: Request, current: Any, ui: UiContext, request_id: UUID) -> dict[str, object]:
    view = ReadRequestTrace(
        request.app.state.uow_factory,
        clock=request.app.state.clock,
        policies=request.app.state.policies,
    ).execute(
        actor_user_id=current.profile.user_id,
        request_id=request_id,
        correlation_id=request.state.request_id,
    )
    detail = ReadRequestDetail(
        request.app.state.uow_factory,
        clock=request.app.state.clock,
        policies=request.app.state.policies,
    ).execute(
        actor_user_id=current.profile.user_id,
        request_id=request_id,
        request_id_header=request.state.request_id,
    )
    trace = dict(view.trace)
    facts = trace.get("facts_snapshot")
    rules = trace.get("rules_evaluated")
    alternatives = trace.get("alternatives")
    veto = trace.get("veto")
    selector = trace.get("approver_selector")
    fact_map = {
        str(item.get("fact")): item.get("value")
        for item in (facts if isinstance(facts, list) else [])
        if isinstance(item, dict)
    }
    return {
        "trace": trace,
        "request_view": detail.request,
        "absence": detail.absence,
        "facts": facts if isinstance(facts, list) else [],
        "fact_map": fact_map,
        "rules": rules if isinstance(rules, list) else [],
        "alternatives": alternatives if isinstance(alternatives, dict) else {},
        "veto": veto if isinstance(veto, dict) else {},
        "selector": selector if isinstance(selector, dict) else {},
        "reason_label": _reason_label(trace.get("reason_code"), ui),
        "replay": view.replay,
        "replay_ok": bool(view.replay is not None and view.replay.ok),
        "trace_json": json.dumps(trace, ensure_ascii=False, indent=2, sort_keys=True),
        "csrf_token": current.csrf_token,
    }


@router.get("/requests/{request_id}/trace", name="trace", response_class=HTMLResponse)
def trace_page(
    request: Request,
    request_id: UUID,
    current: RequiredDep,
    clock: ClockDep,
    uow: UowDep,
    policies: PoliciesDep,
) -> Response:
    ui = _ui(request, current)
    fragment = request.query_params.get("fragment")
    if fragment is not None and fragment not in _FRAGMENTS:
        raise ApplicationError("unknown_fragment", status=422)
    context = _context(request, current, ui, request_id)
    if fragment is not None:
        return render(
            request,
            _FRAGMENTS[fragment],
            shell_context(request, ui, current=current, active="", **context),
        )
    if request.headers.get("HX-Request") == "true":
        return render(
            request,
            "partials/trace/content.html",
            shell_context(request, ui, current=current, active="", **context),
        )
    return render_page(
        request,
        ui,
        "pages/trace.html",
        current=current,
        active="",
        context=context,
    )
