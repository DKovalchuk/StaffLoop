"""HTML routes for the hiring requisitions page (T17 P08a, SPEC/05_UI.md §5.8).

The page is a thin rendering layer: authorization, validation and the mutation live in the
application/domain layers. The two-step F-08 wizard posts to the canonical route with a
UI-only ``_step`` marker; step 1 renders step 2, and the final submit calls
``CreateRequisition`` with the idempotency key carried by the form.
"""

from __future__ import annotations

import hmac
import json
import re
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Annotated, Any
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response

from staffloop.application.hiring.common import hr_allowed
from staffloop.application.hiring.offers import OFFER_MANAGE, CreateOffer
from staffloop.application.hiring.pipeline import (
    AttachManualProfile,
    CreateCandidate,
    CreateInterview,
    CreateRequisition,
    ListCandidates,
    ListRequisitions,
    ParseCv,
    ProposeInterviewSlots,
    SubmitScorecard,
)
from staffloop.application.hiring.views import offer_accept_link
from staffloop.application.identity.authenticate import SessionContext
from staffloop.application.ports.identity import ApplicationError, AuthenticationFailed
from staffloop.domain.hiring.candidate import (
    CandidateStatus,
    InterviewMode,
    ProposedSlot,
    Recommendation,
)
from staffloop.domain.hiring.scoring import CRITERION_KEYS, criteria_payload
from staffloop.domain.identity_access.access import AuthorizationDenied
from staffloop.domain.people.contract import ContractTerm
from staffloop.domain.shared.errors import (
    ConcurrencyConflict,
    DomainError,
    InvalidTransition,
    InvariantViolation,
)
from staffloop.domain.shared.value_objects import DateRange
from staffloop.infrastructure.availability.calendars import load_holiday_calendar
from staffloop.interfaces.api.deps import canonical_request_hash
from staffloop.interfaces.web.layout import render_page
from staffloop.interfaces.web.pages import ClockDep, RequiredDep, UowDep, _ui
from staffloop.interfaces.web.render import UiContext, render

router = APIRouter(tags=["web"], include_in_schema=False)

TERM_TYPES = ("indefinite", "fixed_term")
ACTIVE = "/hr/requisitions"
CANDIDATES_ACTIVE = "/hr/candidates"
CANDIDATE_ALL_STATUSES = tuple(status.value for status in CandidateStatus)
CANDIDATE_BOARD_STATUSES = tuple(
    status.value for status in CandidateStatus if status is not CandidateStatus.REJECTED
)
CANDIDATE_FRAGMENTS = {
    "candidates.board": "partials/hiring/candidate_board.html",
}
CANDIDATE_SOURCES = ("referral", "careers_page", "agency", "other")
INTERVIEW_MODES = ("onsite", "video")
RECOMMENDATIONS = tuple(item.value for item in Recommendation)
CANDIDATE_READ_PERMISSION = "hiring.candidate.read"
_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
FRAGMENTS = {
    "requisitions.list": "partials/hiring/requisition_list.html",
    "requisitions.form": "partials/hiring/requisition_step1.html",
}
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
    key = f"hiring.error.{code}"
    return (
        ui.translator.t(key) if ui.translator.has(key) else ui.translator.t("hiring.error.generic")
    )


def _parse_iso(value: str) -> date | None:
    try:
        return date.fromisoformat(value)
    except (TypeError, ValueError):
        return None


def _decimal(value: str) -> Decimal | None:
    try:
        return Decimal(value)
    except (InvalidOperation, ValueError):
        return None


def _label(options: Any, group: str, value: str) -> str:
    for item in options.get(group, []):
        if item.get("value") == value:
            return str(item.get("label", ""))
    return ""


def _step1_values(
    *,
    title: str,
    org_unit_id: str,
    position_id: str,
    headcount: str,
    term_type: str,
) -> dict[str, str]:
    return {
        "title": title,
        "org_unit_id": org_unit_id,
        "position_id": position_id,
        "headcount": headcount,
        "term_type": term_type,
    }


def _step1_errors(values: dict[str, str], options: Any) -> list[str]:
    errors: list[str] = []
    if not 3 <= len(values["title"].strip()) <= 200:
        errors.append("title")
    if _label(options, "org_units", values["org_unit_id"]) == "":
        errors.append("org_unit")
    if _label(options, "positions", values["position_id"]) == "":
        errors.append("position")
    try:
        headcount = int(values["headcount"])
    except (TypeError, ValueError):
        headcount = 0
    if not 1 <= headcount <= 10:
        errors.append("headcount")
    if values["term_type"] not in TERM_TYPES:
        errors.append("term_type")
    return errors


def _step2_errors(values: dict[str, str], options: Any) -> list[str]:
    errors: list[str] = []
    if _parse_iso(values["target_start_date"]) is None:
        errors.append("target_start_date")
    if not 10 <= len(values["reason"]) <= 2000:
        errors.append("reason")
    if _label(options, "managers", values["hiring_manager_employee_id"]) == "":
        errors.append("hiring_manager")
    if values["salary_min"] or values["salary_max"]:
        salary_min = _decimal(values["salary_min"])
        salary_max = _decimal(values["salary_max"])
        if (
            salary_min is None
            or salary_max is None
            or not salary_min.is_finite()
            or not salary_max.is_finite()
            or salary_min < 0
            or salary_max < 0
            or salary_min > salary_max
        ):
            errors.append("salary_range")
    return errors


def _step1_review(values: dict[str, str], options: Any) -> dict[str, str]:
    if not values:
        return {}
    return {
        "title": values.get("title", ""),
        "org_unit": _label(options, "org_units", values.get("org_unit_id", "")),
        "position": _label(options, "positions", values.get("position_id", "")),
        "headcount": values.get("headcount", ""),
        "term_type": values.get("term_type", ""),
    }


def _board(request: Request, current: SessionContext) -> dict[str, Any]:
    """Load the P08a table model, the wizard choices and the authorization decision."""
    board = ListRequisitions(
        request.app.state.uow_factory,
        clock=request.app.state.clock,
    ).execute(
        actor_user_id=current.profile.user_id,
        org_unit_id=None,
        open_only=False,
        page=1,
        page_size=100,
        request_id=request.state.request_id,
        include_board=True,
    )
    items = board["items"] if isinstance(board["items"], list) else []
    options = board["options"] if isinstance(board["options"], dict) else {}
    return {"items": items, "options": options, "meta": board.get("meta", {})}


def _context(
    board: dict[str, Any],
    ui: UiContext,
    *,
    view: str = "create",
    wizard_step: int = 1,
    values: dict[str, str] | None = None,
    errors: list[str] | None = None,
    idempotency_key: str | None = None,
) -> dict[str, Any]:
    form_values = values or {}
    codes = list(dict.fromkeys(errors or []))
    return {
        **board,
        "view": view,
        "wizard_step": wizard_step,
        "form_values": form_values,
        "form_errors": [_error_text(ui, code) for code in codes],
        "idempotency_key": idempotency_key or uuid4().hex,
        "step1_review": _step1_review(form_values, board["options"]),
        "salary_open": bool(
            form_values.get("salary_min")
            or form_values.get("salary_max")
            or "salary_range" in codes
        ),
        "term_types": TERM_TYPES,
    }


def _shell(
    request: Request, ui: UiContext, current: SessionContext, context: dict[str, Any]
) -> dict[str, object]:
    from staffloop.interfaces.web.layout import shell_context

    return shell_context(request, ui, current=current, active=ACTIVE, **context)


def _render(
    request: Request,
    ui: UiContext,
    current: SessionContext,
    context: dict[str, Any],
    *,
    template: str | None = None,
    status_code: int = 200,
) -> Response:
    if template is not None and request.headers.get("HX-Request") == "true":
        return render(
            request,
            template,
            _shell(request, ui, current, context),
            status_code=status_code,
        )
    return render_page(
        request,
        ui,
        "pages/hiring/requisitions.html",
        current=current,
        active=ACTIVE,
        context=context,
        status_code=status_code,
    )


@router.get(ACTIVE, name="requisitions", response_class=HTMLResponse)
def requisitions_page(request: Request, current: RequiredDep) -> Response:
    ui = _ui(request, current)
    requested_view = request.query_params.get("view", "list")
    view = requested_view if requested_view in {"list", "create"} else "list"
    context = _context(_board(request, current), ui, view=view)
    fragment = request.query_params.get("fragment")
    if fragment is not None:
        template = FRAGMENTS.get(fragment)
        if template is None:
            raise ApplicationError("unknown_fragment", status=422)
        return render(request, template, _shell(request, ui, current, context))
    return _render(request, ui, current, context)


@router.post(ACTIVE)
def requisitions_create(
    request: Request,
    current: RequiredDep,
    clock: ClockDep,
    uow: UowDep,
    step: Annotated[str, Form(alias="_step")] = "1",
    title: Annotated[str, Form()] = "",
    org_unit_id: Annotated[str, Form()] = "",
    position_id: Annotated[str, Form()] = "",
    headcount: Annotated[str, Form()] = "",
    term_type: Annotated[str, Form()] = "",
    target_start_date: Annotated[str, Form()] = "",
    reason: Annotated[str, Form()] = "",
    hiring_manager_employee_id: Annotated[str, Form()] = "",
    salary_min: Annotated[str, Form()] = "",
    salary_max: Annotated[str, Form()] = "",
    csrf: Annotated[str, Form(alias="_csrf")] = "",
    idempotency_key: Annotated[str, Form(alias="_idempotency_key")] = "",
) -> Response:
    ui = _ui(request, current)
    if not _csrf_ok(request, current, csrf):
        raise AuthenticationFailed("csrf_failed", status=403)
    if step not in {"1", "2"}:
        raise ApplicationError("validation_failed", status=422)
    values = {
        **_step1_values(
            title=title,
            org_unit_id=org_unit_id,
            position_id=position_id,
            headcount=headcount,
            term_type=term_type,
        ),
        "target_start_date": target_start_date,
        "reason": reason,
        "hiring_manager_employee_id": hiring_manager_employee_id,
        "salary_min": salary_min,
        "salary_max": salary_max,
    }
    board = _board(request, current)
    options = board["options"]
    step1 = _step1_errors(values, options)

    if step == "1":
        if step1:
            context = _context(board, ui, wizard_step=1, values=values, errors=step1)
            return _render(
                request,
                ui,
                current,
                context,
                template="partials/hiring/requisition_step1.html",
                status_code=422,
            )
        context = _context(board, ui, wizard_step=2, values=values)
        return _render(
            request,
            ui,
            current,
            context,
            template="partials/hiring/requisition_step2.html",
        )

    errors = step1 + _step2_errors(values, options)
    if errors:
        wizard_step = 1 if step1 else 2
        template = (
            "partials/hiring/requisition_step1.html"
            if step1
            else "partials/hiring/requisition_step2.html"
        )
        context = _context(board, ui, wizard_step=wizard_step, values=values, errors=errors)
        return _render(request, ui, current, context, template=template, status_code=422)

    key = idempotency_key or request.headers.get("Idempotency-Key", "")
    if not _IDEMPOTENCY.match(key):
        raise ApplicationError("invalid_idempotency_key", status=400)

    body: dict[str, object] = {
        "title": title.strip(),
        "org_unit_id": org_unit_id,
        "position_id": position_id,
        "headcount": int(headcount),
        "term_type": term_type,
        "fte": 1.0,
        "salary_range": (
            {
                "min": {"amount": f"{Decimal(salary_min):.2f}", "currency": "MDL"},
                "max": {"amount": f"{Decimal(salary_max):.2f}", "currency": "MDL"},
            }
            if salary_min and salary_max
            else None
        ),
        "target_start_date": target_start_date,
        "reason": reason,
        "hiring_manager_employee_id": hiring_manager_employee_id,
        "locale": ui.locale,
    }
    try:
        CreateRequisition(uow, clock=clock).execute(
            actor_user_id=current.profile.user_id,
            title=title.strip(),
            org_unit_id=UUID(org_unit_id),
            position_id=UUID(position_id),
            headcount=int(headcount),
            term_type=ContractTerm(term_type),
            fte=Decimal("1.0"),
            salary_min=Decimal(salary_min) if salary_min else None,
            salary_max=Decimal(salary_max) if salary_max else None,
            currency="MDL",
            target_start_date=date.fromisoformat(target_start_date),
            reason=reason,
            hiring_manager_employee_id=UUID(hiring_manager_employee_id),
            idempotency_key=key,
            request_hash=canonical_request_hash("POST", request.url.path, body),
            method="POST",
            path=request.url.path,
            request_id=request.state.request_id,
        )
    except DomainError as exc:
        code = exc.code if ui.translator.has(f"hiring.error.{exc.code}") else "generic"
        context = _context(
            board, ui, wizard_step=2, values=values, errors=[code], idempotency_key=key
        )
        return _render(
            request,
            ui,
            current,
            context,
            template="partials/hiring/requisition_step2.html",
            status_code=_status_for(exc),
        )

    location = f"{ACTIVE}?flash=requisition_created"
    if request.headers.get("HX-Request") == "true":
        return Response(status_code=204, headers={"HX-Redirect": location})
    return RedirectResponse(location, status_code=303)


def _candidate_board(
    request: Request, current: SessionContext, *, status: str | None
) -> dict[str, Any]:
    """Load the P08b board rows and per-status counters; the use case authorizes the actor."""
    board = ListCandidates(
        request.app.state.uow_factory,
        clock=request.app.state.clock,
    ).execute(
        actor_user_id=current.profile.user_id,
        requisition_id=None,
        candidate_id=None,
        interview_id=None,
        assigned_to_me=False,
        status=status,
        query=None,
        page=1,
        page_size=100,
        request_id=request.state.request_id,
        include_board=True,
    )
    items = board["items"] if isinstance(board["items"], list) else []
    counts = board["counts"] if isinstance(board["counts"], dict) else {}
    requisitions = board["requisitions"] if isinstance(board["requisitions"], list) else []
    interviewers = board["interviewers"] if isinstance(board["interviewers"], list) else []
    return {
        "items": items,
        "counts": counts,
        "requisitions": requisitions,
        "interviewers": interviewers,
    }


def _candidate_context(
    board: dict[str, Any],
    ui: UiContext,
    *,
    view: str = "list",
    status_filter: str | None,
    values: dict[str, str] | None = None,
    errors: list[str] | None = None,
    idempotency_key: str | None = None,
    candidate_id: str | None = None,
    offline: bool = False,
    profile_values: dict[str, str] | None = None,
    profile_errors: list[str] | None = None,
    profile_key: str | None = None,
    interview_slots: list[dict[str, Any]] | None = None,
    interview_values: dict[str, Any] | None = None,
    interview_errors: list[str] | None = None,
    interview_key: str | None = None,
    scorecard_values: dict[str, str] | None = None,
    scorecard_errors: list[str] | None = None,
    scorecard_key: str | None = None,
) -> dict[str, Any]:
    items = board["items"]
    counts = board["counts"]
    codes = list(dict.fromkeys(errors or []))
    profile_codes = list(dict.fromkeys(profile_errors or []))
    interview_codes = list(dict.fromkeys(interview_errors or []))
    scorecard_codes = list(dict.fromkeys(scorecard_errors or []))
    rejected_status = CandidateStatus.REJECTED.value
    selected = (
        next((item for item in items if item.get("id") == candidate_id), None)
        if candidate_id
        else None
    )
    columns = [
        {
            "status": status,
            "count": counts.get(status, 0),
            "items": [item for item in items if item.get("status") == status],
        }
        for status in CANDIDATE_BOARD_STATUSES
    ]
    if status_filter == rejected_status:
        columns = []
    elif status_filter:
        columns = [column for column in columns if column["status"] == status_filter]
    return {
        "view": view,
        "columns": columns,
        "rejected": {
            "status": rejected_status,
            "count": counts.get(rejected_status, 0),
            "items": [item for item in items if item.get("status") == rejected_status],
        },
        "show_rejected": status_filter in (None, rejected_status),
        "counts": counts,
        "status_filter": status_filter or "",
        "board_statuses": CANDIDATE_BOARD_STATUSES,
        "all_statuses": CANDIDATE_ALL_STATUSES,
        "requisitions": board["requisitions"],
        "sources": CANDIDATE_SOURCES,
        "form_values": values or {},
        "form_errors": [
            ui.translator.t(f"hiring.candidates.error.{code}")
            if ui.translator.has(f"hiring.candidates.error.{code}")
            else ui.translator.t("hiring.candidates.error.generic")
            for code in codes
        ],
        "idempotency_key": idempotency_key or uuid4().hex,
        "selected": selected,
        "profile_offline": offline,
        "profile_values": profile_values or {},
        "profile_key": profile_key or uuid4().hex,
        "profile_errors": [
            ui.translator.t(f"hiring.candidates.error.{code}")
            if ui.translator.has(f"hiring.candidates.error.{code}")
            else ui.translator.t("hiring.candidates.error.profile_generic")
            for code in profile_codes
        ],
        "interviewers": board["interviewers"],
        "interview_modes": INTERVIEW_MODES,
        "interview_slots": interview_slots or [],
        "interview_slots_json": json.dumps(interview_slots or [], ensure_ascii=False),
        "interview_values": interview_values or {},
        "interview_key": interview_key or uuid4().hex,
        "interview_errors": [
            ui.translator.t(f"hiring.interview.error.{code}")
            if ui.translator.has(f"hiring.interview.error.{code}")
            else ui.translator.t("hiring.interview.error.generic")
            for code in interview_codes
        ],
        "criteria": criteria_payload(),
        "recommendations": RECOMMENDATIONS,
        "scorecard_values": scorecard_values or {},
        "scorecard_key": scorecard_key or uuid4().hex,
        "scorecard_errors": [
            ui.translator.t(f"hiring.scorecard.error.{code}")
            if ui.translator.has(f"hiring.scorecard.error.{code}")
            else ui.translator.t("hiring.scorecard.error.generic")
            for code in scorecard_codes
        ],
    }


def _candidate_shell(
    request: Request, ui: UiContext, current: SessionContext, context: dict[str, Any]
) -> dict[str, object]:
    from staffloop.interfaces.web.layout import shell_context

    return shell_context(request, ui, current=current, active=CANDIDATES_ACTIVE, **context)


def _scoped_candidate(
    request: Request, current: SessionContext, candidate_id: UUID
) -> dict[str, Any]:
    """The interviewer read path: exactly the assigned candidate, via ListCandidates."""
    result = ListCandidates(
        request.app.state.uow_factory,
        clock=request.app.state.clock,
    ).execute(
        actor_user_id=current.profile.user_id,
        requisition_id=None,
        candidate_id=candidate_id,
        interview_id=None,
        assigned_to_me=False,
        status=None,
        query=None,
        page=1,
        page_size=1,
        request_id=request.state.request_id,
        include_scoped=True,
    )
    items = result["items"] if isinstance(result["items"], list) else []
    if not items or not isinstance(items[0].get("interview_context"), dict):
        raise ApplicationError("not_found", status=404)
    return items[0]


def _scoped_context(
    item: dict[str, Any],
    ui: UiContext,
    *,
    values: dict[str, str] | None = None,
    errors: list[str] | None = None,
    key: str | None = None,
) -> dict[str, Any]:
    codes = list(dict.fromkeys(errors or []))
    return {
        "candidate": item,
        "interview": item["interview_context"],
        "criteria": item["interview_context"]["criteria"],
        "recommendations": RECOMMENDATIONS,
        "scorecard_values": values or {},
        "scorecard_key": key or uuid4().hex,
        "scorecard_errors": [
            ui.translator.t(f"hiring.scorecard.error.{code}")
            if ui.translator.has(f"hiring.scorecard.error.{code}")
            else ui.translator.t("hiring.scorecard.error.generic")
            for code in codes
        ],
        "scoped": True,
    }


def _scoped_page(request: Request, current: SessionContext, ui: UiContext, raw: str) -> Response:
    try:
        candidate_id = UUID(raw)
    except ValueError:
        raise ApplicationError("not_found", status=404) from None
    item = _scoped_candidate(request, current, candidate_id)
    return render_page(
        request,
        ui,
        "pages/hiring/candidate_scoped.html",
        current=current,
        active=CANDIDATES_ACTIVE,
        context=_scoped_context(item, ui),
    )


@router.get(CANDIDATES_ACTIVE, name="candidates", response_class=HTMLResponse)
def candidates_page(request: Request, current: RequiredDep) -> Response:
    ui = _ui(request, current)
    requested_view = request.query_params.get("view", "list")
    view = requested_view if requested_view in {"list", "create"} else "list"
    status = request.query_params.get("status") or None
    raw_candidate = request.query_params.get("candidate_id") or None
    if raw_candidate is not None and not hr_allowed(current.profile, CANDIDATE_READ_PERMISSION):
        return _scoped_page(request, current, ui, raw_candidate)
    candidate_id = raw_candidate
    if status is not None and status not in CANDIDATE_ALL_STATUSES:
        raise ApplicationError("validation_failed", status=422)
    if candidate_id is not None:
        status = None
    fragment = request.query_params.get("fragment")
    if fragment is not None and fragment not in CANDIDATE_FRAGMENTS:
        raise ApplicationError("unknown_fragment", status=422)
    board = _candidate_board(request, current, status=status)
    if candidate_id is not None and not any(
        item.get("id") == candidate_id for item in board["items"]
    ):
        raise ApplicationError("not_found", status=404)
    context = _candidate_context(
        board,
        ui,
        view=view,
        status_filter=status,
        candidate_id=candidate_id,
        offline=request.app.state.settings.offline,
    )
    if fragment is not None:
        return render(
            request,
            CANDIDATE_FRAGMENTS[fragment],
            _candidate_shell(request, ui, current, context),
        )
    return render_page(
        request,
        ui,
        "pages/hiring/candidates.html",
        current=current,
        active=CANDIDATES_ACTIVE,
        context=context,
    )


def _candidate_errors(values: dict[str, str], options: Any) -> list[str]:
    errors: list[str] = []
    if not 1 <= len(values["first_name"].strip()) <= 100:
        errors.append("first_name")
    if not 1 <= len(values["last_name"].strip()) <= 100:
        errors.append("last_name")
    if not _EMAIL.match(values["email"].strip()):
        errors.append("email")
    if values["source"] not in CANDIDATE_SOURCES:
        errors.append("source")
    if _label({"requisitions": options}, "requisitions", values["requisition_id"]) == "":
        errors.append("requisition")
    if len(values["phone"]) > 32:
        errors.append("phone")
    return errors


def _render_candidate_form(
    request: Request,
    ui: UiContext,
    current: SessionContext,
    context: dict[str, Any],
    *,
    status_code: int = 200,
) -> Response:
    if request.headers.get("HX-Request") == "true":
        return render(
            request,
            "partials/hiring/candidate_form.html",
            _candidate_shell(request, ui, current, context),
            status_code=status_code,
        )
    return render_page(
        request,
        ui,
        "pages/hiring/candidates.html",
        current=current,
        active=CANDIDATES_ACTIVE,
        context=context,
        status_code=status_code,
    )


@router.post(CANDIDATES_ACTIVE)
def candidates_create(
    request: Request,
    current: RequiredDep,
    clock: ClockDep,
    uow: UowDep,
    first_name: Annotated[str, Form()] = "",
    last_name: Annotated[str, Form()] = "",
    email: Annotated[str, Form()] = "",
    source: Annotated[str, Form()] = "",
    requisition_id: Annotated[str, Form()] = "",
    phone: Annotated[str, Form()] = "",
    csrf: Annotated[str, Form(alias="_csrf")] = "",
    idempotency_key: Annotated[str, Form(alias="_idempotency_key")] = "",
) -> Response:
    ui = _ui(request, current)
    if not _csrf_ok(request, current, csrf):
        raise AuthenticationFailed("csrf_failed", status=403)
    values = {
        "first_name": first_name,
        "last_name": last_name,
        "email": email,
        "source": source,
        "requisition_id": requisition_id,
        "phone": phone,
    }
    board = _candidate_board(request, current, status=None)
    errors = _candidate_errors(values, board["requisitions"])
    if errors:
        context = _candidate_context(
            board, ui, view="create", status_filter=None, values=values, errors=errors
        )
        return _render_candidate_form(request, ui, current, context, status_code=422)
    key = idempotency_key or request.headers.get("Idempotency-Key", "")
    if not _IDEMPOTENCY.match(key):
        raise ApplicationError("invalid_idempotency_key", status=400)
    body: dict[str, object] = {
        "requisition_id": requisition_id,
        "first_name": first_name.strip(),
        "last_name": last_name.strip(),
        "email": email.strip(),
        "phone": phone or None,
        "source": source,
        "cv_document_id": None,
        "locale": ui.locale,
        "profile": None,
    }
    try:
        CreateCandidate(uow, clock=clock).execute(
            actor_user_id=current.profile.user_id,
            requisition_id=UUID(requisition_id),
            first_name=first_name.strip(),
            last_name=last_name.strip(),
            email=email.strip(),
            phone=phone or None,
            source=source,
            locale=ui.locale,
            profile=None,
            idempotency_key=key,
            request_hash=canonical_request_hash("POST", request.url.path, body),
            method="POST",
            path=request.url.path,
            request_id=request.state.request_id,
        )
    except DomainError as exc:
        code = exc.code if ui.translator.has(f"hiring.candidates.error.{exc.code}") else "generic"
        context = _candidate_context(
            board,
            ui,
            view="create",
            status_filter=None,
            values=values,
            errors=[code],
            idempotency_key=key,
        )
        return _render_candidate_form(request, ui, current, context, status_code=_status_for(exc))
    location = f"{CANDIDATES_ACTIVE}?flash=candidate_created"
    if request.headers.get("HX-Request") == "true":
        return Response(status_code=204, headers={"HX-Redirect": location})
    return RedirectResponse(location, status_code=303)


def _split_skills(value: str) -> tuple[str, ...]:
    return tuple(part.strip() for part in re.split(r"[,;\n]+", value) if part.strip())


def _profile_errors(values: dict[str, str]) -> list[str]:
    errors: list[str] = []
    if not 1 <= len(values["current_role"].strip()) <= 200:
        errors.append("profile_role")
    try:
        years = int(values["years"])
    except (TypeError, ValueError):
        years = -1
    if not 0 <= years <= 60:
        errors.append("profile_years")
    skills = _split_skills(values["skills"])
    if not skills or len(skills) > 20 or any(len(skill) > 100 for skill in skills):
        errors.append("profile_skills")
    if not 1 <= len(values["notes"].strip()) <= 3000:
        errors.append("profile_notes")
    return errors


def _candidate_profile_error(
    request: Request,
    ui: UiContext,
    current: SessionContext,
    board: dict[str, Any],
    candidate_id: UUID,
    *,
    values: dict[str, str],
    codes: list[str],
    status_code: int,
    key: str | None = None,
) -> Response:
    context = _candidate_context(
        board,
        ui,
        status_filter=None,
        candidate_id=str(candidate_id),
        offline=request.app.state.settings.offline,
        profile_values=values,
        profile_errors=codes,
        profile_key=key,
    )
    return render_page(
        request,
        ui,
        "pages/hiring/candidates.html",
        current=current,
        active=CANDIDATES_ACTIVE,
        context=context,
        status_code=status_code,
    )


@router.post("/hr/candidates/{candidate_id}/profile")
def candidate_profile_create(
    request: Request,
    current: RequiredDep,
    clock: ClockDep,
    uow: UowDep,
    candidate_id: UUID,
    current_role: Annotated[str, Form()] = "",
    years: Annotated[str, Form()] = "",
    skills: Annotated[str, Form()] = "",
    notes: Annotated[str, Form()] = "",
    csrf: Annotated[str, Form(alias="_csrf")] = "",
    idempotency_key: Annotated[str, Form(alias="_idempotency_key")] = "",
) -> Response:
    ui = _ui(request, current)
    if not _csrf_ok(request, current, csrf):
        raise AuthenticationFailed("csrf_failed", status=403)
    values = {
        "current_role": current_role,
        "years": years,
        "skills": skills,
        "notes": notes,
    }
    board = _candidate_board(request, current, status=None)
    if not any(item.get("id") == str(candidate_id) for item in board["items"]):
        raise ApplicationError("not_found", status=404)
    errors = _profile_errors(values)
    if errors:
        return _candidate_profile_error(
            request, ui, current, board, candidate_id, values=values, codes=errors, status_code=422
        )
    key = idempotency_key or request.headers.get("Idempotency-Key", "")
    if not _IDEMPOTENCY.match(key):
        raise ApplicationError("invalid_idempotency_key", status=400)
    skill_list = _split_skills(skills)
    body: dict[str, object] = {
        "current_role": current_role.strip(),
        "years": int(years),
        "skills": list(skill_list),
        "notes": notes.strip(),
    }
    try:
        AttachManualProfile(uow, clock=clock).execute(
            actor_user_id=current.profile.user_id,
            candidate_id=candidate_id,
            current_role=current_role.strip(),
            years=int(years),
            skills=skill_list,
            notes=notes.strip(),
            idempotency_key=key,
            request_hash=canonical_request_hash("POST", request.url.path, body),
            method="POST",
            path=request.url.path,
            request_id=request.state.request_id,
        )
    except DomainError as exc:
        code = (
            exc.code
            if ui.translator.has(f"hiring.candidates.error.{exc.code}")
            else "profile_generic"
        )
        return _candidate_profile_error(
            request,
            ui,
            current,
            board,
            candidate_id,
            values=values,
            codes=[code],
            status_code=_status_for(exc),
            key=key,
        )
    return RedirectResponse(
        f"{CANDIDATES_ACTIVE}?candidate_id={candidate_id}&flash=candidate_profile_saved",
        status_code=303,
    )


@router.post("/hr/candidates/{candidate_id}/parse-cv")
def candidate_parse_cv(
    request: Request,
    current: RequiredDep,
    clock: ClockDep,
    uow: UowDep,
    candidate_id: UUID,
    csrf: Annotated[str, Form(alias="_csrf")] = "",
    idempotency_key: Annotated[str, Form(alias="_idempotency_key")] = "",
) -> Response:
    ui = _ui(request, current)
    if not _csrf_ok(request, current, csrf):
        raise AuthenticationFailed("csrf_failed", status=403)
    key = idempotency_key or request.headers.get("Idempotency-Key", "")
    if not _IDEMPOTENCY.match(key):
        raise ApplicationError("invalid_idempotency_key", status=400)
    board = _candidate_board(request, current, status=None)
    if not any(item.get("id") == str(candidate_id) for item in board["items"]):
        raise ApplicationError("not_found", status=404)
    body: dict[str, object] = {
        "document_id": None,
        "advance_to_screening": False,
        "force_llm": False,
    }
    try:
        ParseCv(uow, clock=clock).execute(
            actor_user_id=current.profile.user_id,
            candidate_id=candidate_id,
            document_id=None,
            advance_to_screening=False,
            force_llm=False,
            offline=bool(request.app.state.settings.offline),
            idempotency_key=key,
            request_hash=canonical_request_hash("POST", request.url.path, body),
            method="POST",
            path=request.url.path,
            request_id=request.state.request_id,
        )
    except DomainError as exc:
        code = (
            exc.code
            if ui.translator.has(f"hiring.candidates.error.{exc.code}")
            else "profile_generic"
        )
        return _candidate_profile_error(
            request,
            ui,
            current,
            board,
            candidate_id,
            values={},
            codes=[code],
            status_code=_status_for(exc),
            key=key,
        )
    return RedirectResponse(
        f"{CANDIDATES_ACTIVE}?candidate_id={candidate_id}&flash=cv_parsed",
        status_code=303,
    )


def _interviewer_values(raw: list[str] | None, options: Any) -> tuple[UUID, ...]:
    known = {str(item.get("value")) for item in options}
    unique: list[str] = []
    for item in raw or []:
        value = str(item).strip()
        if value and value in known and value not in unique:
            unique.append(value)
    return tuple(UUID(value) for value in unique)


def _interview_errors(raw: list[str] | None, mode: str, options: Any) -> list[str]:
    errors: list[str] = []
    if not 2 <= len(_interviewer_values(raw, options)) <= 3:
        errors.append("interviewers")
    if mode not in INTERVIEW_MODES:
        errors.append("mode")
    return errors


def _parse_slots(value: str) -> tuple[tuple[datetime, datetime], ...] | None:
    try:
        payload = json.loads(value)
    except (TypeError, ValueError):
        return None
    if not isinstance(payload, list) or len(payload) != 3:
        return None
    parsed: list[tuple[datetime, datetime]] = []
    for item in payload:
        if not isinstance(item, dict):
            return None
        try:
            parsed.append(
                (
                    datetime.fromisoformat(str(item["start_at"])),
                    datetime.fromisoformat(str(item["end_at"])),
                )
            )
        except (KeyError, TypeError, ValueError):
            return None
    return tuple(parsed)


def _candidate_interview_error(
    request: Request,
    ui: UiContext,
    current: SessionContext,
    board: dict[str, Any],
    candidate_id: UUID,
    *,
    slots: list[dict[str, Any]] | None = None,
    values: dict[str, Any] | None = None,
    codes: list[str],
    status_code: int,
    key: str | None = None,
) -> Response:
    context = _candidate_context(
        board,
        ui,
        status_filter=None,
        candidate_id=str(candidate_id),
        offline=request.app.state.settings.offline,
        interview_slots=slots,
        interview_values=values,
        interview_errors=codes,
        interview_key=key,
    )
    return render_page(
        request,
        ui,
        "pages/hiring/candidates.html",
        current=current,
        active=CANDIDATES_ACTIVE,
        context=context,
        status_code=status_code,
    )


@router.post("/hr/candidates/{candidate_id}/interview/slots")
def candidate_interview_slots(
    request: Request,
    current: RequiredDep,
    clock: ClockDep,
    uow: UowDep,
    candidate_id: UUID,
    interviewer_employee_ids: Annotated[list[str] | None, Form()] = None,
    mode: Annotated[str, Form()] = "",
    csrf: Annotated[str, Form(alias="_csrf")] = "",
) -> Response:
    ui = _ui(request, current)
    if not _csrf_ok(request, current, csrf):
        raise AuthenticationFailed("csrf_failed", status=403)
    values: dict[str, Any] = {
        "interviewer_employee_ids": interviewer_employee_ids or [],
        "mode": mode,
    }
    board = _candidate_board(request, current, status=None)
    if not any(item.get("id") == str(candidate_id) for item in board["items"]):
        raise ApplicationError("not_found", status=404)
    errors = _interview_errors(interviewer_employee_ids, mode, board["interviewers"])
    if errors:
        return _candidate_interview_error(
            request, ui, current, board, candidate_id, values=values, codes=errors, status_code=422
        )
    now = clock.now()
    window = DateRange(starts_on=now.date(), ends_on=now.date() + timedelta(days=7))
    try:
        slots = list(
            ProposeInterviewSlots(uow, clock=clock, calendars=load_holiday_calendar).execute(
                actor_user_id=current.profile.user_id,
                interviewer_employee_ids=_interviewer_values(
                    interviewer_employee_ids, board["interviewers"]
                ),
                window=window,
                duration_minutes=60,
                request_id=request.state.request_id,
            )
        )
    except DomainError as exc:
        code = exc.code if ui.translator.has(f"hiring.interview.error.{exc.code}") else "generic"
        return _candidate_interview_error(
            request,
            ui,
            current,
            board,
            candidate_id,
            values=values,
            codes=[code],
            status_code=_status_for(exc),
        )
    if not slots:
        return _candidate_interview_error(
            request,
            ui,
            current,
            board,
            candidate_id,
            values=values,
            codes=["no_slots"],
            status_code=422,
        )
    context = _candidate_context(
        board,
        ui,
        status_filter=None,
        candidate_id=str(candidate_id),
        offline=request.app.state.settings.offline,
        interview_slots=slots,
        interview_values=values,
    )
    return render_page(
        request,
        ui,
        "pages/hiring/candidates.html",
        current=current,
        active=CANDIDATES_ACTIVE,
        context=context,
    )


@router.post("/hr/candidates/{candidate_id}/interview")
def candidate_interview_create(
    request: Request,
    current: RequiredDep,
    clock: ClockDep,
    uow: UowDep,
    candidate_id: UUID,
    interviewer_employee_ids: Annotated[list[str] | None, Form()] = None,
    mode: Annotated[str, Form()] = "",
    selected_slot_index: Annotated[str, Form()] = "",
    slots: Annotated[str, Form()] = "",
    csrf: Annotated[str, Form(alias="_csrf")] = "",
    idempotency_key: Annotated[str, Form(alias="_idempotency_key")] = "",
) -> Response:
    ui = _ui(request, current)
    if not _csrf_ok(request, current, csrf):
        raise AuthenticationFailed("csrf_failed", status=403)
    values: dict[str, Any] = {
        "interviewer_employee_ids": interviewer_employee_ids or [],
        "mode": mode,
    }
    board = _candidate_board(request, current, status=None)
    selected = next((item for item in board["items"] if item.get("id") == str(candidate_id)), None)
    if selected is None:
        raise ApplicationError("not_found", status=404)
    parsed = _parse_slots(slots)
    errors = _interview_errors(interviewer_employee_ids, mode, board["interviewers"])
    try:
        index = int(selected_slot_index)
    except (TypeError, ValueError):
        index = -1
    if not 0 <= index <= 2:
        errors.append("slot")
    if parsed is None:
        errors.append("slot")
        parsed = ()
    proposed = [{"start_at": start.isoformat(), "end_at": end.isoformat()} for start, end in parsed]
    if errors:
        return _candidate_interview_error(
            request,
            ui,
            current,
            board,
            candidate_id,
            slots=proposed,
            values=values,
            codes=errors,
            status_code=422,
        )
    key = idempotency_key or request.headers.get("Idempotency-Key", "")
    if not _IDEMPOTENCY.match(key):
        raise ApplicationError("invalid_idempotency_key", status=400)
    body: dict[str, object] = {
        "interviewer_employee_ids": [
            str(item)
            for item in _interviewer_values(interviewer_employee_ids, board["interviewers"])
        ],
        "mode": mode,
        "selected_slot_index": index,
        "slots": [dict(item) for item in proposed],
        "round": 1,
        "duration_minutes": 60,
    }
    try:
        CreateInterview(uow, clock=clock, calendars=load_holiday_calendar).execute(
            actor_user_id=current.profile.user_id,
            candidate_id=candidate_id,
            requisition_id=UUID(str(selected["requisition_id"])),
            round_no=1,
            interviewer_employee_ids=_interviewer_values(
                interviewer_employee_ids, board["interviewers"]
            ),
            proposed_slots=tuple(ProposedSlot(start_at=start, end_at=end) for start, end in parsed),
            selected_slot_index=index,
            duration_minutes=60,
            mode=InterviewMode(mode),
            idempotency_key=key,
            request_hash=canonical_request_hash("POST", request.url.path, body),
            method="POST",
            path=request.url.path,
            request_id=request.state.request_id,
        )
    except DomainError as exc:
        code = exc.code if ui.translator.has(f"hiring.interview.error.{exc.code}") else "generic"
        return _candidate_interview_error(
            request,
            ui,
            current,
            board,
            candidate_id,
            slots=proposed,
            values=values,
            codes=[code],
            status_code=_status_for(exc),
            key=key,
        )
    return RedirectResponse(
        f"{CANDIDATES_ACTIVE}?candidate_id={candidate_id}&flash=interview_created",
        status_code=303,
    )


def _scorecard_error_page(
    request: Request,
    current: SessionContext,
    ui: UiContext,
    candidate_id: UUID,
    *,
    values: dict[str, str],
    codes: list[str],
    status_code: int,
    key: str | None = None,
) -> Response:
    if hr_allowed(current.profile, CANDIDATE_READ_PERMISSION):
        board = _candidate_board(request, current, status=None)
        if not any(item.get("id") == str(candidate_id) for item in board["items"]):
            raise ApplicationError("not_found", status=404)
        context = _candidate_context(
            board,
            ui,
            status_filter=None,
            candidate_id=str(candidate_id),
            offline=request.app.state.settings.offline,
            scorecard_values=values,
            scorecard_errors=codes,
            scorecard_key=key,
        )
        return render_page(
            request,
            ui,
            "pages/hiring/candidates.html",
            current=current,
            active=CANDIDATES_ACTIVE,
            context=context,
            status_code=status_code,
        )
    item = _scoped_candidate(request, current, candidate_id)
    context = _scoped_context(item, ui, values=values, errors=codes, key=key)
    return render_page(
        request,
        ui,
        "pages/hiring/candidate_scoped.html",
        current=current,
        active=CANDIDATES_ACTIVE,
        context=context,
        status_code=status_code,
    )


@router.post("/hr/candidates/{candidate_id}/scorecard")
def candidate_scorecard_submit(
    request: Request,
    current: RequiredDep,
    clock: ClockDep,
    uow: UowDep,
    candidate_id: UUID,
    interview_id: Annotated[str, Form()] = "",
    recommendation: Annotated[str, Form()] = "",
    summary: Annotated[str, Form()] = "",
    rating_dossier_accuracy: Annotated[str, Form()] = "",
    rating_client_communication: Annotated[str, Form()] = "",
    rating_tooling: Annotated[str, Form()] = "",
    rating_autonomy: Annotated[str, Form()] = "",
    rating_problem_solving: Annotated[str, Form()] = "",
    csrf: Annotated[str, Form(alias="_csrf")] = "",
    idempotency_key: Annotated[str, Form(alias="_idempotency_key")] = "",
) -> Response:
    ui = _ui(request, current)
    if not _csrf_ok(request, current, csrf):
        raise AuthenticationFailed("csrf_failed", status=403)
    values = {
        "interview_id": interview_id,
        "recommendation": recommendation,
        "summary": summary,
        "rating_dossier_accuracy": rating_dossier_accuracy,
        "rating_client_communication": rating_client_communication,
        "rating_tooling": rating_tooling,
        "rating_autonomy": rating_autonomy,
        "rating_problem_solving": rating_problem_solving,
    }
    errors: list[str] = []
    try:
        interview_uuid: UUID | None = UUID(interview_id)
    except ValueError:
        interview_uuid = None
        errors.append("interview")
    raw_ratings = {
        "dossier_accuracy": rating_dossier_accuracy,
        "client_communication": rating_client_communication,
        "tooling": rating_tooling,
        "autonomy": rating_autonomy,
        "problem_solving": rating_problem_solving,
    }
    ratings: dict[str, int] = {}
    for criterion_key, raw in raw_ratings.items():
        try:
            value = int(raw)
        except (TypeError, ValueError):
            errors.append("ratings")
            continue
        if not 1 <= value <= 5:
            errors.append("ratings")
            continue
        ratings[criterion_key] = value
    if set(ratings) != CRITERION_KEYS:
        errors.append("ratings")
    if recommendation not in RECOMMENDATIONS:
        errors.append("recommendation")
    if not 1 <= len(summary.strip()) <= 4000:
        errors.append("summary")
    codes = list(dict.fromkeys(errors))
    if codes:
        return _scorecard_error_page(
            request, current, ui, candidate_id, values=values, codes=codes, status_code=422
        )
    key = idempotency_key or request.headers.get("Idempotency-Key", "")
    if not _IDEMPOTENCY.match(key):
        raise ApplicationError("invalid_idempotency_key", status=400)
    assert interview_uuid is not None
    body: dict[str, object] = {
        "interview_id": str(interview_uuid),
        "candidate_id": str(candidate_id),
        "interviewer_user_id": str(current.profile.user_id),
        "ratings": ratings,
        "recommendation": recommendation,
        "summary": summary.strip(),
    }
    try:
        SubmitScorecard(uow, clock=clock).execute(
            actor_user_id=current.profile.user_id,
            interview_id=interview_uuid,
            candidate_id=candidate_id,
            interviewer_user_id=current.profile.user_id,
            recommendation=Recommendation(recommendation),
            ratings=ratings,
            summary=summary.strip(),
            strengths=None,
            concerns=None,
            idempotency_key=key,
            request_hash=canonical_request_hash("POST", request.url.path, body),
            method="POST",
            path=request.url.path,
            request_id=request.state.request_id,
        )
    except DomainError as exc:
        code = exc.code if ui.translator.has(f"hiring.scorecard.error.{exc.code}") else "generic"
        return _scorecard_error_page(
            request,
            current,
            ui,
            candidate_id,
            values=values,
            codes=[code],
            status_code=_status_for(exc),
            key=key,
        )
    return RedirectResponse(
        f"{CANDIDATES_ACTIVE}?candidate_id={candidate_id}&flash=scorecard_submitted",
        status_code=303,
    )


def _offer_error_text(ui: UiContext, code: str) -> str:
    key = f"hiring.offer.error.{code}"
    return (
        ui.translator.t(key)
        if ui.translator.has(key)
        else ui.translator.t("hiring.offer.error.generic")
    )


def _offer_error_code(exc: DomainError) -> str:
    """Surface the domain reason behind a wrapped 409 (scorecards incomplete)."""
    if exc.code == "state_conflict":
        cause = exc.__cause__
        if isinstance(cause, DomainError) and cause.code == "candidate.offer.scorecards_incomplete":
            return "scorecards_incomplete"
    return exc.code


def _parse_datetime_local(value: str, tz: ZoneInfo) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(value)
    except (TypeError, ValueError):
        return None
    return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=tz)


def _offer_data(request: Request, current: SessionContext, candidate_id: UUID) -> dict[str, Any]:
    """Candidate, requisition and F-13 choices for the wizard (server-side reads)."""
    if not hr_allowed(current.profile, OFFER_MANAGE):
        raise ApplicationError("forbidden", status=403)
    board = ListCandidates(
        request.app.state.uow_factory,
        clock=request.app.state.clock,
    ).execute(
        actor_user_id=current.profile.user_id,
        requisition_id=None,
        candidate_id=candidate_id,
        interview_id=None,
        assigned_to_me=False,
        status=None,
        query=None,
        page=1,
        page_size=1,
        request_id=request.state.request_id,
        include_board=True,
    )
    items = board["items"] if isinstance(board["items"], list) else []
    if not items:
        raise ApplicationError("not_found", status=404)
    candidate = items[0]
    requisition_board = _board(request, current)
    requisition = next(
        (
            row
            for row in requisition_board["items"]
            if row.get("id") == candidate.get("requisition_id")
        ),
        None,
    )
    if requisition is None:
        raise ApplicationError("not_found", status=404)
    return {
        "candidate": candidate,
        "requisition": requisition,
        "options": requisition_board["options"],
        "offer_schedules": board.get("offer_schedules") or [],
    }


def _offer_step1_errors(values: dict[str, str], options: Any, requisition: Any) -> list[str]:
    errors: list[str] = []
    if _label(options, "positions", values.get("position_id", "")) == "":
        errors.append("position")
    if _parse_iso(values.get("start_date", "")) is None:
        errors.append("start_date")
    salary = _decimal(values.get("salary", ""))
    if salary is None or not salary.is_finite() or salary <= 0:
        errors.append("salary")
    else:
        low = requisition.get("salary_min") if isinstance(requisition, dict) else None
        high = requisition.get("salary_max") if isinstance(requisition, dict) else None
        if (
            isinstance(low, dict)
            and isinstance(high, dict)
            and not Decimal(str(low["amount"])) <= salary <= Decimal(str(high["amount"]))
        ):
            errors.append("salary_range")
    try:
        probation = int(values.get("probation_months", ""))
    except (TypeError, ValueError):
        probation = -1
    if not 0 <= probation <= 6:
        errors.append("probation")
    return errors


def _offer_step2_errors(
    values: dict[str, str],
    schedules: Any,
    requisition: Any,
    *,
    now: datetime,
    tz: ZoneInfo,
) -> list[str]:
    errors: list[str] = []
    known = {str(item.get("value")) for item in schedules}
    if values.get("work_schedule_id", "") not in known:
        errors.append("schedule")
    expires = _parse_datetime_local(values.get("expires_at", ""), tz)
    if expires is None or expires <= now:
        errors.append("expires_at")
    end_date = values.get("end_date", "")
    term_type = requisition.get("term_type") if isinstance(requisition, dict) else None
    if term_type == "fixed_term":
        if _parse_iso(end_date) is None:
            errors.append("end_date_required")
    elif end_date:
        errors.append("end_date_forbidden")
    return errors


def _offer_context(
    data: dict[str, Any],
    ui: UiContext,
    *,
    step: int | str = 1,
    values: dict[str, str] | None = None,
    errors: list[str] | None = None,
    idempotency_key: str | None = None,
    result: dict[str, Any] | None = None,
) -> dict[str, Any]:
    codes = list(dict.fromkeys(errors or []))
    return {
        **data,
        "wizard_step": step,
        "form_values": values or {},
        "form_errors": [_offer_error_text(ui, code) for code in codes],
        "idempotency_key": idempotency_key or uuid4().hex,
        "offer_result": result,
    }


def _offer_shell(
    request: Request, ui: UiContext, current: SessionContext, context: dict[str, Any]
) -> dict[str, object]:
    from staffloop.interfaces.web.layout import shell_context

    return shell_context(request, ui, current=current, active=CANDIDATES_ACTIVE, **context)


def _offer_render(
    request: Request,
    ui: UiContext,
    current: SessionContext,
    context: dict[str, Any],
    *,
    template: str,
    status_code: int = 200,
) -> Response:
    if request.headers.get("HX-Request") == "true":
        return render(
            request,
            template,
            _offer_shell(request, ui, current, context),
            status_code=status_code,
        )
    return render_page(
        request,
        ui,
        "pages/hiring/offer.html",
        current=current,
        active=CANDIDATES_ACTIVE,
        context=context,
        status_code=status_code,
    )


@router.get("/hr/candidates/{candidate_id}/offer", response_class=HTMLResponse)
def offer_wizard_page(request: Request, current: RequiredDep, candidate_id: UUID) -> Response:
    ui = _ui(request, current)
    data = _offer_data(request, current, candidate_id)
    context = _offer_context(data, ui)
    return render_page(
        request,
        ui,
        "pages/hiring/offer.html",
        current=current,
        active=CANDIDATES_ACTIVE,
        context=context,
    )


@router.post("/hr/candidates/{candidate_id}/offer")
def offer_wizard_submit(
    request: Request,
    current: RequiredDep,
    clock: ClockDep,
    uow: UowDep,
    candidate_id: UUID,
    step: Annotated[str, Form(alias="_step")] = "1",
    position_id: Annotated[str, Form()] = "",
    start_date: Annotated[str, Form()] = "",
    salary: Annotated[str, Form()] = "",
    probation_months: Annotated[str, Form()] = "",
    work_schedule_id: Annotated[str, Form()] = "",
    expires_at: Annotated[str, Form()] = "",
    end_date: Annotated[str, Form()] = "",
    send: Annotated[str, Form()] = "",
    csrf: Annotated[str, Form(alias="_csrf")] = "",
    idempotency_key: Annotated[str, Form(alias="_idempotency_key")] = "",
) -> Response:
    ui = _ui(request, current)
    if not _csrf_ok(request, current, csrf):
        raise AuthenticationFailed("csrf_failed", status=403)
    if step not in {"1", "2"}:
        raise ApplicationError("validation_failed", status=422)
    data = _offer_data(request, current, candidate_id)
    values = {
        "position_id": position_id,
        "start_date": start_date,
        "salary": salary,
        "probation_months": probation_months,
        "work_schedule_id": work_schedule_id,
        "expires_at": expires_at,
        "end_date": end_date,
        "send": send,
    }
    tz = ZoneInfo(request.app.state.settings.business_timezone)
    now = clock.now()
    step1_errors = _offer_step1_errors(values, data["options"], data["requisition"])
    if step == "1":
        if step1_errors:
            context = _offer_context(data, ui, step=1, values=values, errors=step1_errors)
            return _offer_render(
                request,
                ui,
                current,
                context,
                template="partials/hiring/offer_step1.html",
                status_code=422,
            )
        context = _offer_context(data, ui, step=2, values=values)
        return _offer_render(
            request, ui, current, context, template="partials/hiring/offer_step2.html"
        )
    errors = step1_errors + _offer_step2_errors(
        values, data["offer_schedules"], data["requisition"], now=now, tz=tz
    )
    if errors:
        wizard_step = 1 if step1_errors else 2
        template = (
            "partials/hiring/offer_step1.html"
            if step1_errors
            else "partials/hiring/offer_step2.html"
        )
        context = _offer_context(data, ui, step=wizard_step, values=values, errors=errors)
        return _offer_render(request, ui, current, context, template=template, status_code=422)
    key = idempotency_key or request.headers.get("Idempotency-Key", "")
    if not _IDEMPOTENCY.match(key):
        raise ApplicationError("invalid_idempotency_key", status=400)
    salary_value = _decimal(values["salary"])
    expires = _parse_datetime_local(values["expires_at"], tz)
    assert salary_value is not None and expires is not None
    send_flag = bool(send)
    body: dict[str, object] = {
        "candidate_id": str(candidate_id),
        "requisition_id": str(data["requisition"]["id"]),
        "position_id": values["position_id"],
        "start_date": values["start_date"],
        "salary": {"amount": f"{salary_value:.2f}", "currency": "MDL"},
        "probation_months": int(values["probation_months"]),
        "work_schedule_id": values["work_schedule_id"],
        "end_date": values["end_date"] or None,
        "expires_at": expires.isoformat(),
        "locale": ui.locale,
        "send": send_flag,
    }
    try:
        mutation = CreateOffer(
            uow,
            clock=clock,
            documents=getattr(request.app.state, "hiring_documents", None),
        ).execute(
            actor_user_id=current.profile.user_id,
            candidate_id=candidate_id,
            requisition_id=UUID(str(data["requisition"]["id"])),
            position_id=UUID(values["position_id"]),
            start_date=date.fromisoformat(values["start_date"]),
            salary=salary_value,
            currency="MDL",
            probation_months=int(values["probation_months"]),
            work_schedule_id=UUID(values["work_schedule_id"]),
            end_date=date.fromisoformat(values["end_date"]) if values["end_date"] else None,
            expires_at=expires,
            send=send_flag,
            locale=ui.locale,
            idempotency_key=key,
            request_hash=canonical_request_hash("POST", request.url.path, body),
            method="POST",
            path=request.url.path,
            request_id=request.state.request_id,
        )
    except DomainError as exc:
        code = _offer_error_code(exc)
        context = _offer_context(
            data, ui, step=2, values=values, errors=[code], idempotency_key=key
        )
        return _offer_render(
            request,
            ui,
            current,
            context,
            template="partials/hiring/offer_step2.html",
            status_code=_status_for(exc),
        )
    document = mutation.body.get("document") if isinstance(mutation.body, dict) else None
    document_id = document.get("id") if isinstance(document, dict) else None
    link = (
        offer_accept_link(document_id, mutation.token)
        if mutation.token is not None and document_id is not None
        else ""
    )
    result = {
        "offer_no": mutation.body.get("offer_no", ""),
        "accept_link": link,
        "sent": send_flag,
    }
    context = _offer_context(
        data, ui, step="result", values=values, idempotency_key=key, result=result
    )
    return _offer_render(
        request, ui, current, context, template="partials/hiring/offer_result.html"
    )


__all__ = ["router"]
