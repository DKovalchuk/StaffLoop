"""HTML routes for the personal and team calendars (T07 P04/P06)."""

from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, Response

from staffloop.application.absences.pages import CalendarView, ReadMyCalendar, ReadTeamCalendar
from staffloop.application.identity.authenticate import SessionContext
from staffloop.application.ports.identity import ApplicationError
from staffloop.domain.identity_access.access import AuthorizationDenied
from staffloop.interfaces.web.calendar_labels import holiday_labels
from staffloop.interfaces.web.layout import render_page
from staffloop.interfaces.web.pages import ClockDep, PoliciesDep, RequiredDep, UowDep, _ui
from staffloop.interfaces.web.render import UiContext, render

router = APIRouter(tags=["web"], include_in_schema=False)

SELF_SERVICE_ROLES = frozenset({"employee", "manager", "director", "hr", "accountant"})
_FRAGMENTS = {
    "calendar.month": "partials/calendar/month.html",
    "calendar.day": "partials/calendar/day_panel.html",
}
_TEAM_FRAGMENTS = {"team-calendar.month": "partials/calendar/team_month.html"}


def _month_param(request: Request) -> tuple[int, int]:
    raw = request.query_params.get("month")
    if raw is None:
        now = request.app.state.clock.now()
        return now.year, now.month
    try:
        year_text, month_text = raw.split("-", 1)
        year, month = int(year_text), int(month_text)
    except (ValueError, AttributeError):
        raise ApplicationError("invalid_month", status=422) from None
    if not (2000 <= year <= 2099 and 1 <= month <= 12):
        raise ApplicationError("invalid_month", status=422)
    return year, month


def _shift(year: int, month: int, delta: int) -> str:
    index = year * 12 + (month - 1) + delta
    return f"{index // 12:04d}-{index % 12 + 1:02d}"


def _base_context(
    request: Request, ui: UiContext, current: SessionContext, year: int, month: int
) -> dict[str, object]:
    return {
        "month_title": ui.fmt.month_year(date(year, month, 1)),
        "holiday_labels": holiday_labels(year, ui.locale),
        "month_param": f"{year:04d}-{month:02d}",
        "prev_month": _shift(year, month, -1),
        "next_month": _shift(year, month, 1),
        "today": request.app.state.clock.now().date(),
        "csrf_token": current.csrf_token,
    }


def _selected_day(
    request: Request,
    calendar: CalendarView,
    labels: dict[date, str],
) -> dict[str, object] | None:
    raw = request.query_params.get("day")
    if not raw:
        return None
    try:
        selected = date.fromisoformat(raw)
    except ValueError:
        raise ApplicationError("invalid_day", status=422) from None
    for week in calendar.weeks:
        for day in week.days:
            if day.day == selected and day.in_month:
                return {
                    "day": selected,
                    "is_holiday": day.is_holiday,
                    "is_hram": day.is_hram,
                    "is_weekend": day.is_weekend,
                    "is_today": day.is_today,
                    "holiday_name": labels.get(selected),
                    "absences": day.absences,
                }
    raise ApplicationError("invalid_day", status=422)


@router.get("/me/calendar", name="my_calendar", response_class=HTMLResponse)
def my_calendar(
    request: Request,
    current: RequiredDep,
    clock: ClockDep,
    uow: UowDep,
    policies: PoliciesDep,
) -> Response:
    if not SELF_SERVICE_ROLES & set(current.profile.role_codes):
        raise AuthorizationDenied("forbidden", status=403)
    ui = _ui(request, current)
    fragment = request.query_params.get("fragment")
    if fragment is not None and fragment not in _FRAGMENTS:
        raise ApplicationError("unknown_fragment", status=422)
    year, month = _month_param(request)
    calendar = ReadMyCalendar(uow, clock=clock).execute(  # type: ignore[arg-type]
        actor_user_id=current.profile.user_id,
        year=year,
        month=month,
        locale=ui.locale,
        request_id=request.state.request_id,
    )
    context = _base_context(request, ui, current, year, month)
    context["calendar"] = calendar
    labels = holiday_labels(year, ui.locale)
    context["selected_day"] = _selected_day(request, calendar, labels)
    if fragment is not None:
        from staffloop.interfaces.web.layout import shell_context

        return render(
            request,
            _FRAGMENTS[fragment],
            shell_context(request, ui, current=current, active="/me/calendar", **context),
        )
    if request.headers.get("HX-Request") == "true":
        from staffloop.interfaces.web.layout import shell_context

        return render(
            request,
            "partials/calendar/month.html",
            shell_context(request, ui, current=current, active="/me/calendar", **context),
        )
    return render_page(
        request,
        ui,
        "pages/calendar_me.html",
        current=current,
        active="/me/calendar",
        context=context,
    )


@router.get("/manager/team-calendar", name="team_calendar", response_class=HTMLResponse)
def team_calendar(
    request: Request,
    current: RequiredDep,
    clock: ClockDep,
    uow: UowDep,
    policies: PoliciesDep,
) -> Response:
    ui = _ui(request, current)
    fragment = request.query_params.get("fragment")
    if fragment is not None and fragment not in _TEAM_FRAGMENTS:
        raise ApplicationError("unknown_fragment", status=422)
    year, month = _month_param(request)
    calendar = ReadTeamCalendar(uow, clock=clock).execute(  # type: ignore[arg-type]
        actor_user_id=current.profile.user_id,
        year=year,
        month=month,
        locale=ui.locale,
        request_id=request.state.request_id,
    )
    context = _base_context(request, ui, current, year, month)
    context["calendar"] = calendar
    if fragment is not None:
        from staffloop.interfaces.web.layout import shell_context

        return render(
            request,
            _TEAM_FRAGMENTS[fragment],
            shell_context(request, ui, current=current, active="/manager/team-calendar", **context),
        )
    if request.headers.get("HX-Request") == "true":
        from staffloop.interfaces.web.layout import shell_context

        return render(
            request,
            "partials/calendar/team_month.html",
            shell_context(request, ui, current=current, active="/manager/team-calendar", **context),
        )
    return render_page(
        request,
        ui,
        "pages/calendar_team.html",
        current=current,
        active="/manager/team-calendar",
        context=context,
    )
