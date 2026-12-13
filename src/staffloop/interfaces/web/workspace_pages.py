"""UI-only workspace pages: directory, profile, growth, pay, events and role desks.

Everything on these pages is demo content from :mod:`mock_data`; no mutation reaches the
domain or the database. Real routes (requests, calendars, inbox, trace, demo ledger) stay in
their own modules.
"""

from __future__ import annotations

from datetime import date
from typing import Annotated

from fastapi import APIRouter, Query, Request
from fastapi.responses import HTMLResponse

from staffloop.application.identity.authenticate import SessionContext
from staffloop.application.ports.identity import ApplicationError
from staffloop.domain.identity_access.access import AuthorizationDenied
from staffloop.interfaces.web.layout import render_page
from staffloop.interfaces.web.mock_data import (
    ANNOUNCEMENTS,
    COURSES,
    GOALS,
    PEOPLE,
    REVIEWS,
    SCHEDULE,
    MockPerson,
    birthdays,
    direct_reports,
    directory,
    manager_of,
    payslips_for,
    people,
    person,
    person_for_profile,
    team_for,
    units,
    upcoming_events,
)
from staffloop.interfaces.web.pages import CurrentDep, _ui

router = APIRouter(tags=["web"], include_in_schema=False)

SELF_SERVICE_ROLES = frozenset({"employee", "manager", "director", "hr", "accountant"})
MANAGER_ROLES = frozenset({"manager", "director"})
HR_ROLES = frozenset({"hr", "director"})
FINANCE_ROLES = frozenset({"accountant", "director"})
EXEC_ROLES = frozenset({"director", "owner"})


def _require_roles(current: SessionContext, roles: frozenset[str]) -> None:
    if not roles & set(current.profile.role_codes):
        raise AuthorizationDenied("forbidden", status=403)


def _can_view_comp(current: SessionContext, target_slug: str) -> bool:
    target = person(target_slug)
    if target is not None and current.profile.display_name == target.name:
        return True
    return bool({"hr", "director", "owner"} & set(current.profile.role_codes))


def _person_context(person_obj: MockPerson) -> dict[str, object]:
    return {
        "person": person_obj,
        "manager": manager_of(person_obj),
        "reports": direct_reports(person_obj),
        "team": team_for(person_obj),
        "events": upcoming_events()[:3],
        "birthdays": birthdays(),
        "schedule": SCHEDULE,
        "goals": GOALS,
        "reviews": REVIEWS,
        "courses": COURSES,
    }


@router.get("/me/profile", name="my_profile", response_class=HTMLResponse)
def my_profile(request: Request, current: CurrentDep) -> HTMLResponse:
    ui = _ui(request, current)
    mock_person = person_for_profile(current.profile)
    context = _person_context(mock_person)
    context["can_view_comp"] = True
    return render_page(
        request,
        ui,
        "pages/workspace/profile.html",
        current=current,
        active="/me/profile",
        context=context,
    )


@router.get("/directory", name="directory", response_class=HTMLResponse)
def directory_page(
    request: Request,
    current: CurrentDep,
    q: Annotated[str, Query(max_length=80)] = "",
    unit: Annotated[str, Query(max_length=80)] = "",
    role: Annotated[str, Query(max_length=80)] = "",
) -> HTMLResponse:
    ui = _ui(request, current)
    items = directory(query=q, unit=unit, role=role)
    context = {
        "people": items,
        "units": units(),
        "query": q,
        "selected_unit": unit,
        "selected_role": role,
        "role_options": tuple(
            (
                code,
                ui.translator.t(f"role.{code}") if ui.translator.has(f"role.{code}") else code,
            )
            for code in sorted({item.role_code for item in PEOPLE})
        ),
        "total": len(PEOPLE),
        "current_person": person_for_profile(current.profile),
    }
    return render_page(
        request,
        ui,
        "pages/workspace/directory.html",
        current=current,
        active="/directory",
        context=context,
    )


@router.get("/directory/{slug}", name="directory_person", response_class=HTMLResponse)
def directory_person(request: Request, current: CurrentDep, slug: str) -> HTMLResponse:
    ui = _ui(request, current)
    mock_person = person(slug)
    if mock_person is None:
        raise ApplicationError("not_found", status=404)
    context = _person_context(mock_person)
    context["can_view_comp"] = _can_view_comp(current, slug)
    context["is_self"] = current.profile.display_name == mock_person.name
    return render_page(
        request,
        ui,
        "pages/workspace/person.html",
        current=current,
        active="/directory",
        context=context,
    )


@router.get("/me/payroll", name="my_payroll", response_class=HTMLResponse)
def my_payroll(request: Request, current: CurrentDep) -> HTMLResponse:
    _require_roles(current, SELF_SERVICE_ROLES)
    ui = _ui(request, current)
    mock_person = person_for_profile(current.profile)
    return render_page(
        request,
        ui,
        "pages/workspace/payroll.html",
        current=current,
        active="/me/payroll",
        context={"person": mock_person, "payslips": payslips_for(mock_person)},
    )


@router.get("/me/growth", name="my_growth", response_class=HTMLResponse)
def my_growth(request: Request, current: CurrentDep) -> HTMLResponse:
    _require_roles(current, SELF_SERVICE_ROLES)
    ui = _ui(request, current)
    mock_person = person_for_profile(current.profile)
    return render_page(
        request,
        ui,
        "pages/workspace/growth.html",
        current=current,
        active="/me/growth",
        context=_person_context(mock_person),
    )


@router.get("/me/schedule", name="my_schedule", response_class=HTMLResponse)
def my_schedule(request: Request, current: CurrentDep) -> HTMLResponse:
    _require_roles(current, SELF_SERVICE_ROLES)
    ui = _ui(request, current)
    mock_person = person_for_profile(current.profile)
    return render_page(
        request,
        ui,
        "pages/workspace/schedule.html",
        current=current,
        active="/me/schedule",
        context={
            **_person_context(mock_person),
            "week_start": date(2026, 6, 15),
        },
    )


@router.get("/company/events", name="company_events", response_class=HTMLResponse)
def company_events(
    request: Request,
    current: CurrentDep,
    kind: Annotated[str, Query(max_length=40)] = "",
) -> HTMLResponse:
    ui = _ui(request, current)
    allowed = {"company", "product", "people", "finance"}
    if kind and kind not in allowed:
        raise ApplicationError("invalid_filter", status=422)
    return render_page(
        request,
        ui,
        "pages/workspace/events.html",
        current=current,
        active="/company/events",
        context={
            "events": upcoming_events(kind=kind),
            "selected_kind": kind,
            "announcements": ANNOUNCEMENTS,
            "birthdays": birthdays(),
        },
    )


@router.get("/company/overview", name="company_overview", response_class=HTMLResponse)
def company_overview(request: Request, current: CurrentDep) -> HTMLResponse:
    _require_roles(current, EXEC_ROLES)
    ui = _ui(request, current)
    return render_page(
        request,
        ui,
        "pages/workspace/company.html",
        current=current,
        active="/company/overview",
        context={
            "headcount": 64,
            "open_roles": 7,
            "attrition": "8.4%",
            "engagement": "4.4 / 5",
            "events": upcoming_events()[:3],
            "announcements": ANNOUNCEMENTS,
        },
    )


@router.get("/manager/team", name="manager_team", response_class=HTMLResponse)
def manager_team(request: Request, current: CurrentDep) -> HTMLResponse:
    _require_roles(current, MANAGER_ROLES)
    ui = _ui(request, current)
    mock_person = person_for_profile(current.profile)
    reports = direct_reports(mock_person)
    return render_page(
        request,
        ui,
        "pages/workspace/team.html",
        current=current,
        active="/manager/team",
        context={
            "person": mock_person,
            "reports": reports,
            "team": reports or (mock_person,),
            "pending": 2,
            "events": upcoming_events()[:3],
        },
    )


@router.get("/hr/workspace", name="hr_workspace", response_class=HTMLResponse)
def hr_workspace(request: Request, current: CurrentDep) -> HTMLResponse:
    _require_roles(current, HR_ROLES)
    ui = _ui(request, current)
    return render_page(
        request,
        ui,
        "pages/workspace/hr.html",
        current=current,
        active="/hr/workspace",
        context={
            "onboarding": people()[:3],
            "headcount": 64,
            "open_roles": 7,
            "documents_due": 12,
            "events": upcoming_events()[:3],
        },
    )


@router.get("/finance/overview", name="finance_overview", response_class=HTMLResponse)
def finance_overview(request: Request, current: CurrentDep) -> HTMLResponse:
    _require_roles(current, FINANCE_ROLES)
    ui = _ui(request, current)
    return render_page(
        request,
        ui,
        "pages/workspace/finance.html",
        current=current,
        active="/finance/overview",
        context={
            "payroll_fund": 1120000,
            "paid_pct": 68,
            "invoices_open": 14,
            "exports_due": 3,
            "events": upcoming_events()[:3],
        },
    )
