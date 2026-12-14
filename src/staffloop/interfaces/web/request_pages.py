"""HTML routes for the employee request list, leave wizard and sick report (T07 P03)."""

from __future__ import annotations

import contextlib
import hmac
import re
from datetime import date
from typing import Annotated, Any
from uuid import UUID, uuid4

from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response

from staffloop.application.absences.pages import ReadRequestDetail
from staffloop.application.absences.queries import ListMyRequests
from staffloop.application.absences.workflow import RecordSickLeave, SubmitLeaveRequest
from staffloop.application.identity.authenticate import SessionContext
from staffloop.application.offboarding import (
    ReadMyOffboardingCase,
    ResignationEligibility,
    SubmitResignation,
)
from staffloop.application.ports.identity import ApplicationError, AuthenticationFailed
from staffloop.domain.identity_access.access import AuthorizationDenied
from staffloop.domain.shared.errors import (
    ConcurrencyConflict,
    DomainError,
    InvalidTransition,
    InvariantViolation,
)
from staffloop.infrastructure.availability.calendars import load_holiday_calendar
from staffloop.interfaces.api.deps import canonical_request_hash
from staffloop.interfaces.web.layout import render_page
from staffloop.interfaces.web.pages import (
    ClockDep,
    PoliciesDep,
    RequiredDep,
    UowDep,
    _ui,
)
from staffloop.interfaces.web.render import UiContext, render

router = APIRouter(tags=["web"], include_in_schema=False)

SELF_SERVICE_ROLES = frozenset({"employee", "manager", "director", "hr", "accountant"})
LEAVE_TYPES = (
    "annual",
    "unpaid",
    "maternity",
    "parental_paid",
    "parental_unpaid",
    "time_off",
)
_IDEMPOTENCY = re.compile(r"^[A-Za-z0-9._:-]{8,128}$")
_FRAGMENTS = {
    "requests.list": "partials/requests/list.html",
    "requests.form": "partials/requests/form.html",
    "requests.review": "partials/requests/review.html",
    "requests.alternatives": "partials/requests/alternatives.html",
}


def _require_self_service(current: SessionContext) -> None:
    if not SELF_SERVICE_ROLES & set(current.profile.role_codes):
        raise AuthorizationDenied("forbidden", status=403)


def _csrf_ok(request: Request, current: SessionContext, token: str) -> bool:
    token = token or request.headers.get("X-CSRF-Token", "")
    if not token:
        return False
    codec: Any = request.app.state.tokens
    return hmac.compare_digest(codec.token_hash(token), current.session.csrf_hash)


def _idempotency_ok(value: str) -> bool:
    return bool(_IDEMPOTENCY.match(value))


def _idempotency_value(value: str, request: Request) -> str:
    return value or request.headers.get("Idempotency-Key", "")


def _parse_iso(value: str) -> date | None:
    try:
        return date.fromisoformat(value)
    except (TypeError, ValueError):
        return None


def _status_for(exc: DomainError) -> int:
    if isinstance(exc, AuthorizationDenied | InvariantViolation):
        return 422 if isinstance(exc, InvariantViolation) else int(getattr(exc, "status", 403))
    if isinstance(exc, ConcurrencyConflict | InvalidTransition):
        return 409
    return int(getattr(exc, "status", 422))


def _result_reason(result: object | None, ui: UiContext) -> str:
    trace = getattr(result, "trace", None)
    if not isinstance(trace, dict):
        return ""
    code = trace.get("reason_code")
    if not code:
        return ""
    key = f"policy.reason.{str(code).lower()}"
    return ui.translator.t(key) if ui.translator.has(key) else str(code)


def _result_alternatives(result: object | None, ui: UiContext) -> list[dict[str, object]]:
    trace = getattr(result, "trace", None)
    if not isinstance(trace, dict):
        return []
    alternatives = trace.get("alternatives")
    raw = alternatives.get("items") if isinstance(alternatives, dict) else []
    rows: list[dict[str, object]] = []
    for item in raw if isinstance(raw, list) else []:
        if not isinstance(item, dict):
            continue
        code = item.get("reason_code")
        key = f"policy.reason.{str(code).lower()}" if code else ""
        rows.append(
            {
                "rank": item.get("rank"),
                "start_on": item.get("start_on"),
                "end_on": item.get("end_on"),
                "charged_amount": item.get("charged_amount"),
                "reason_label": (
                    ui.translator.t(key) if key and ui.translator.has(key) else str(code or "")
                ),
            }
        )
    return rows


def _request_context(
    request: Request,
    ui: UiContext,
    current: SessionContext,
    *,
    view: str = "",
    values: dict[str, str] | None = None,
    errors: list[str] | None = None,
    result: object | None = None,
    error_target: str = "leave",
    resignation_values: dict[str, str] | None = None,
    resignation_errors: list[str] | None = None,
) -> dict[str, object]:
    messages = [
        (
            ui.translator.t(f"requests.error.{code}")
            if ui.translator.has(f"requests.error.{code}")
            else ui.translator.t("errors.validation.detail")
        )
        for code in (errors or [])
    ]
    resignation_messages = [
        (
            ui.translator.t(f"resignation.error.{code}")
            if ui.translator.has(f"resignation.error.{code}")
            else ui.translator.t("errors.validation.detail")
        )
        for code in (resignation_errors or [])
    ]
    resignation = _resignation_context(request, current)
    resignation_case = _resignation_case(request, current, resignation)
    requested_view = view or request.query_params.get("view", "history")
    resolved_view = requested_view if requested_view in _REQUEST_VIEWS else "history"
    if result is not None:
        resolved_view = "history"
    return {
        "view": resolved_view,
        "result_reason": _result_reason(result, ui),
        "result_alternatives": _result_alternatives(result, ui),
        "has_employee": current.profile.employee_id is not None,
        "can_request": (
            current.profile.employee_id is not None
            and "leave.request.read_own" in current.profile.permissions
        ),
        "requests": _list_requests(request, current),
        "leave_types": LEAVE_TYPES,
        "form_values": values or {},
        "leave_form_errors": messages if error_target == "leave" else [],
        "sick_form_errors": messages if error_target == "sick" else [],
        "resignation": resignation,
        "resignation_case": resignation_case,
        "resignation_form_values": resignation_values or {},
        "resignation_form_errors": resignation_messages,
        "resignation_idempotency_key": uuid4().hex,
        "result": result,
        "idempotency_key": str(uuid4()),
        "today": request.app.state.clock.now().date(),
        "csrf_token": current.csrf_token,
    }


_REQUEST_VIEWS = frozenset({"history", "leave", "sick", "resignation"})


def _list_requests(request: Request, current: SessionContext) -> tuple[dict[str, object], ...]:
    if (
        current.profile.employee_id is None
        or "leave.request.read_own" not in current.profile.permissions
    ):
        return ()
    items = ListMyRequests(
        request.app.state.uow_factory,
        clock=request.app.state.clock,
        policies=request.app.state.policies,
    ).execute(actor_user_id=current.profile.user_id, request_id=request.state.request_id)
    filters = request.query_params
    status = filters.get("status")
    absence_type = filters.get("absence_type")
    rows: list[dict[str, object]] = []
    for item in items:
        row = dict(item)
        date_range = row.get("date_range")
        if isinstance(date_range, dict):
            row["starts_on"] = date_range.get("start_date")
            row["ends_on"] = date_range.get("end_date")
        if status and row.get("status") != status:
            continue
        if absence_type and row.get("absence_type") != absence_type:
            continue
        rows.append(row)
    return tuple(rows)


def _resignation_context(request: Request, current: SessionContext) -> dict[str, object]:
    if current.profile.employee_id is None:
        return {
            "can_resign": False,
            "reason_code": "no_employee",
            "active_case_id": None,
            "active_case_status": None,
        }
    return ResignationEligibility(
        request.app.state.uow_factory,
        clock=request.app.state.clock,
    ).execute(actor_user_id=current.profile.user_id)


def _resignation_case(
    request: Request,
    current: SessionContext,
    eligibility: dict[str, object],
) -> dict[str, object] | None:
    raw_case = request.query_params.get("resignation")
    case_id = raw_case or eligibility.get("active_case_id")
    if not case_id:
        return None
    try:
        parsed = UUID(str(case_id))
    except ValueError:
        raise ApplicationError("validation_failed", status=422) from None
    return ReadMyOffboardingCase(
        request.app.state.uow_factory,
        clock=request.app.state.clock,
    ).execute(actor_user_id=current.profile.user_id, case_id=parsed)


def _read_result(request: Request, current: SessionContext, created: str | None) -> object | None:
    if not created:
        return None
    try:
        request_id = UUID(created)
    except ValueError:
        raise ApplicationError("invalid_request_id", status=422) from None
    return ReadRequestDetail(
        request.app.state.uow_factory,
        clock=request.app.state.clock,
        policies=request.app.state.policies,
    ).execute(
        actor_user_id=current.profile.user_id,
        request_id=request_id,
        request_id_header=request.state.request_id,
        self_only=True,
    )


@router.get("/me/requests", name="requests", response_class=HTMLResponse)
def requests_page(
    request: Request,
    current: RequiredDep,
    clock: ClockDep,
    uow: UowDep,
    policies: PoliciesDep,
) -> Response:
    _require_self_service(current)
    ui = _ui(request, current)
    fragment = request.query_params.get("fragment")
    if fragment is not None and fragment not in _FRAGMENTS:
        raise ApplicationError("unknown_fragment", status=422)
    created = request.query_params.get("created")
    if created is not None and not (
        current.profile.employee_id is not None
        and "leave.request.read_own" in current.profile.permissions
    ):
        raise AuthorizationDenied("forbidden", status=403)
    result = _read_result(request, current, created)
    context = _request_context(request, ui, current, result=result)
    if fragment is not None:
        return render(request, _FRAGMENTS[fragment], _layout(request, ui, current, context))
    if request.headers.get("HX-Request") == "true":
        return render(
            request,
            "partials/requests/content.html",
            _layout(request, ui, current, context),
        )
    return render_page(
        request,
        ui,
        "pages/requests.html",
        current=current,
        active="/me/requests",
        context=context,
    )


@router.post("/me/requests")
def requests_create(
    request: Request,
    current: RequiredDep,
    clock: ClockDep,
    uow: UowDep,
    policies: PoliciesDep,
    absence_type: Annotated[str, Form()] = "",
    start_date: Annotated[str, Form()] = "",
    end_date: Annotated[str, Form()] = "",
    unit: Annotated[str, Form()] = "",
    reason: Annotated[str, Form()] = "",
    csrf: Annotated[str, Form(alias="_csrf")] = "",
    idempotency_key: Annotated[str, Form(alias="_idempotency_key")] = "",
) -> Response:
    _require_self_service(current)
    ui = _ui(request, current)
    if not _csrf_ok(request, current, csrf):
        raise AuthenticationFailed("csrf_failed", status=403)
    values = {
        "absence_type": absence_type,
        "start_date": start_date,
        "end_date": end_date,
        "unit": unit,
        "reason": reason,
    }
    errors: list[str] = []
    starts_on = _parse_iso(start_date)
    ends_on = _parse_iso(end_date)
    if absence_type not in LEAVE_TYPES:
        errors.append("unknown_absence_type")
    if starts_on is None or ends_on is None:
        errors.append("invalid_date")
    elif ends_on < starts_on:
        errors.append("end_before_start")
    if len(reason) > 500:
        errors.append("reason_too_long")
    idempotency_key = _idempotency_value(idempotency_key, request)
    if not _idempotency_ok(idempotency_key):
        raise ApplicationError("invalid_idempotency_key", status=400)
    if errors:
        context = _request_context(request, ui, current, view="leave", values=values, errors=errors)
        return _render_form_error(request, ui, current, context, 422)
    assert starts_on is not None and ends_on is not None
    body: dict[str, object] = {
        "absence_type": absence_type,
        "start_date": start_date,
        "end_date": end_date,
        "unit": unit or None,
        "reason": reason or None,
        "supporting_document_ids": [],
        "locale": ui.locale,
    }
    try:
        result = SubmitLeaveRequest(
            uow,  # type: ignore[arg-type]
            clock=clock,
            policies=policies,
        ).execute(
            actor_user_id=current.profile.user_id,
            absence_type_code=absence_type,
            starts_on=starts_on,
            ends_on=ends_on,
            unit=unit or None,
            reason=reason or None,
            supporting_document_ids=(),
            idempotency_key=idempotency_key,
            request_hash=canonical_request_hash("POST", "/me/requests", body),
            method="POST",
            path="/me/requests",
            request_id_header=request.state.request_id,
            request_id=request.state.request_id,
            correlation_id=request.state.correlation_id,
        )
    except DomainError as exc:
        context = _request_context(
            request, ui, current, view="leave", values=values, errors=[exc.code]
        )
        return _render_form_error(
            request,
            ui,
            current,
            context,
            _status_for(exc),
        )
    created = result.body.get("request")
    request_id = created.get("id") if isinstance(created, dict) else None
    location = f"/me/requests?created={request_id}&flash=request_created"
    if request.headers.get("HX-Request") == "true":
        response = Response(
            status_code=204,
            headers={"HX-Redirect": location, "HX-Trigger": '{"requests:changed":{}}'},
        )
    else:
        response = RedirectResponse(
            location, status_code=303, headers={"HX-Trigger": '{"requests:changed":{}}'}
        )
    return response


@router.post("/me/sick")
def sick_create(
    request: Request,
    current: RequiredDep,
    clock: ClockDep,
    uow: UowDep,
    policies: PoliciesDep,
    start_date: Annotated[str, Form()] = "",
    end_date: Annotated[str, Form()] = "",
    certificate_number: Annotated[str, Form()] = "",
    issued_on: Annotated[str, Form()] = "",
    issued_by: Annotated[str, Form()] = "",
    note: Annotated[str, Form()] = "",
    csrf: Annotated[str, Form(alias="_csrf")] = "",
    idempotency_key: Annotated[str, Form(alias="_idempotency_key")] = "",
) -> Response:
    _require_self_service(current)
    ui = _ui(request, current)
    if not _csrf_ok(request, current, csrf):
        raise AuthenticationFailed("csrf_failed", status=403)
    values = {
        "sick_start_date": start_date,
        "sick_end_date": end_date,
        "certificate_number": certificate_number,
        "issued_on": issued_on,
        "issued_by": issued_by,
        "sick_note": note,
    }
    errors: list[str] = []
    starts_on = _parse_iso(start_date)
    ends_on = _parse_iso(end_date)
    certificate_issued_on = _parse_iso(issued_on)
    if starts_on is None or ends_on is None or certificate_issued_on is None:
        errors.append("invalid_date")
    elif ends_on < starts_on:
        errors.append("end_before_start")
    if not certificate_number.strip():
        errors.append("medical_certificate_required")
    if len(note) > 1000:
        errors.append("note_too_long")
    idempotency_key = _idempotency_value(idempotency_key, request)
    if not _idempotency_ok(idempotency_key):
        raise ApplicationError("invalid_idempotency_key", status=400)
    if errors:
        context = _request_context(
            request,
            ui,
            current,
            view="sick",
            values=values,
            errors=errors,
            error_target="sick",
        )
        return _render_form_error(
            request,
            ui,
            current,
            context,
            422,
            template="partials/requests/sick_form.html",
        )
    assert starts_on is not None and ends_on is not None and certificate_issued_on is not None
    body: dict[str, object] = {
        "start_date": start_date,
        "end_date": end_date,
        "medical_certificate": {
            "number": certificate_number,
            "issued_on": issued_on,
            "issued_by": issued_by or None,
        },
        "note": note or None,
        "locale": ui.locale,
    }
    try:
        result = RecordSickLeave(
            uow,  # type: ignore[arg-type]
            clock=clock,
            policies=policies,
        ).execute(
            actor_user_id=current.profile.user_id,
            starts_on=starts_on,
            ends_on=ends_on,
            certificate_number=certificate_number,
            certificate_issued_on=certificate_issued_on,
            certificate_document_id=None,
            note=note or None,
            idempotency_key=idempotency_key,
            request_hash=canonical_request_hash("POST", "/me/sick", body),
            method="POST",
            path="/me/sick",
            request_id_header=request.state.request_id,
            request_id=request.state.request_id,
            correlation_id=request.state.correlation_id,
        )
    except DomainError as exc:
        context = _request_context(
            request,
            ui,
            current,
            view="sick",
            values=values,
            errors=[exc.code],
            error_target="sick",
        )
        return _render_form_error(
            request,
            ui,
            current,
            context,
            _status_for(exc),
            template="partials/requests/sick_form.html",
        )
    created = result.body.get("request")
    request_id = created.get("id") if isinstance(created, dict) else None
    location = f"/me/requests?created={request_id}&flash=sick_recorded"
    if request.headers.get("HX-Request") == "true":
        return Response(
            status_code=204,
            headers={"HX-Redirect": location, "HX-Trigger": '{"requests:changed":{}}'},
        )
    return RedirectResponse(
        location, status_code=303, headers={"HX-Trigger": '{"requests:changed":{}}'}
    )


@router.post("/me/resignation")
def resignation_create(
    request: Request,
    current: RequiredDep,
    clock: ClockDep,
    uow: UowDep,
    resignation_date: Annotated[str, Form()] = "",
    ground: Annotated[str, Form()] = "standard",
    requested_last_working_day: Annotated[str, Form()] = "",
    reason: Annotated[str, Form()] = "",
    handover_note: Annotated[str, Form()] = "",
    csrf: Annotated[str, Form(alias="_csrf")] = "",
    idempotency_key: Annotated[str, Form(alias="_idempotency_key")] = "",
) -> Response:
    _require_self_service(current)
    ui = _ui(request, current)
    if not _csrf_ok(request, current, csrf):
        raise AuthenticationFailed("csrf_failed", status=403)
    values = {
        "resignation_date": resignation_date,
        "ground": ground,
        "requested_last_working_day": requested_last_working_day,
        "reason": reason,
        "handover_note": handover_note,
    }
    errors: list[str] = []
    submitted_on = _parse_iso(resignation_date)
    requested_day = _parse_iso(requested_last_working_day) if requested_last_working_day else None
    if submitted_on is None:
        errors.append("invalid_date")
    if ground not in {"standard", "art_85_2"}:
        errors.append("validation_failed")
    if requested_last_working_day and requested_day is None:
        errors.append("invalid_date")
    if submitted_on is not None and requested_day is not None and requested_day < submitted_on:
        errors.append("requested_before_resignation")
    if len(reason) > 1000:
        errors.append("reason_too_long")
    if len(handover_note) > 2000:
        errors.append("handover_too_long")
    idempotency_key = _idempotency_value(idempotency_key, request)
    if not _idempotency_ok(idempotency_key):
        raise ApplicationError("invalid_idempotency_key", status=400)
    if errors:
        context = _request_context(
            request,
            ui,
            current,
            view="resignation",
            resignation_values=values,
            resignation_errors=errors,
        )
        return _render_form_error(
            request,
            ui,
            current,
            context,
            422,
            template="partials/requests/resignation_form.html",
        )
    assert submitted_on is not None
    body: dict[str, object] = {
        "resignation_date": submitted_on.isoformat(),
        "ground": ground,
        "requested_last_working_day": (
            requested_day.isoformat() if requested_day is not None else None
        ),
        "reason": reason or None,
        "handover_note": handover_note or None,
        "locale": ui.locale,
    }
    calendars = {submitted_on.year: load_holiday_calendar(submitted_on.year)}
    with contextlib.suppress(InvariantViolation):
        calendars[submitted_on.year + 1] = load_holiday_calendar(submitted_on.year + 1)
    try:
        result = SubmitResignation(
            request.app.state.uow_factory,
            clock=clock,
        ).execute(
            actor_user_id=current.profile.user_id,
            resignation_date=submitted_on,
            ground=ground,
            reason=reason or None,
            requested_last_working_day=requested_day,
            handover_note=handover_note or None,
            locale=ui.locale,
            calendars=calendars,
            idempotency_key=idempotency_key,
            request_hash=canonical_request_hash("POST", "/me/resignation", body),
            method="POST",
            path="/me/resignation",
            request_id=request.state.request_id,
        )
    except DomainError as exc:
        context = _request_context(
            request,
            ui,
            current,
            view="resignation",
            resignation_values=values,
            resignation_errors=[exc.code],
        )
        return _render_form_error(
            request,
            ui,
            current,
            context,
            _status_for(exc),
            template="partials/requests/resignation_form.html",
        )
    case = result.body.get("offboarding_case")
    case_id = case.get("id") if isinstance(case, dict) else None
    location = f"/me/requests?resignation={case_id}&flash=resignation_created"
    if request.headers.get("HX-Request") == "true":
        response = Response(
            status_code=204,
            headers={"HX-Redirect": location, "HX-Trigger": '{"requests:changed":{}}'},
        )
    else:
        response = RedirectResponse(
            location, status_code=303, headers={"HX-Trigger": '{"requests:changed":{}}'}
        )
    return response


def _layout(
    request: Request, ui: UiContext, current: SessionContext, context: dict[str, object]
) -> dict[str, object]:
    from staffloop.interfaces.web.layout import shell_context

    return shell_context(request, ui, current=current, active="/me/requests", **context)


def _render_form_error(
    request: Request,
    ui: UiContext,
    current: SessionContext,
    context: dict[str, object],
    status: int,
    *,
    template: str = "partials/requests/form.html",
) -> Response:
    if request.headers.get("HX-Request") == "true":
        return render(
            request,
            template,
            _layout(request, ui, current, context),
            status_code=status,
        )
    return render_page(
        request,
        ui,
        "pages/requests.html",
        current=current,
        active="/me/requests",
        context=context,
        status_code=status,
    )
