"""Read models for the request result panel and the two calendars (T07).

Pages render these immutable view models; no template queries the database and no template
recomputes a verdict, balance or coverage decision.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, timedelta
from uuid import UUID

from babel.dates import format_date

from staffloop.application.absences.cabinet_ports import TeamAbsence
from staffloop.application.absences.ports import (
    PolicyCatalogue,
    RequestUnitOfWork,
    RequestUnitOfWorkFactory,
)
from staffloop.application.ports.identity import AccessProfile, AuthenticationFailed
from staffloop.core.clock import Clock
from staffloop.domain.availability.calendar import HolidayCalendar
from staffloop.domain.availability.intervals import AbsenceInterval
from staffloop.domain.identity_access.access import AuthorizationDenied
from staffloop.domain.platform.audit import AuditRecord
from staffloop.i18n.catalog import formatting_locale


@dataclass(frozen=True, slots=True)
class RequestDetailView:
    request: Mapping[str, object]
    trace: Mapping[str, object] | None
    absence: Mapping[str, object] | None


@dataclass(frozen=True, slots=True)
class CalendarDay:
    day: date
    in_month: bool
    is_today: bool
    is_weekend: bool
    is_holiday: bool
    is_hram: bool
    absences: tuple[Mapping[str, object], ...]
    heat: int
    below_coverage: bool = False


@dataclass(frozen=True, slots=True)
class CalendarWeek:
    number: int
    days: tuple[CalendarDay, ...]


@dataclass(frozen=True, slots=True)
class CalendarView:
    year: int
    month: int
    weeks: tuple[CalendarWeek, ...]
    weekday_labels: tuple[str, ...]
    holiday_count: int
    absence_count: int
    threshold: int = 0


def _can_read_request(
    profile: AccessProfile,
    request: object,
    uow: RequestUnitOfWork,
    *,
    self_only: bool = False,
) -> bool:
    is_requester = getattr(request, "requested_by_user_id", None) == profile.user_id
    if is_requester:
        return True
    if self_only:
        return False
    if {"hr", "director", "owner"} & set(profile.role_codes):
        return True
    if "manager" not in profile.role_codes or not profile.org_unit_ids:
        return False
    subtree = uow.directory.subtree_unit_ids(profile.org_unit_ids[0])
    return getattr(request, "org_unit_id", None) in subtree


def _request_body(request: object, absence_type_code: str | None) -> dict[str, object]:
    status = getattr(request, "status", None)
    unit = getattr(request, "unit", None)
    return {
        "id": str(getattr(request, "id", "")),
        "request_no": getattr(request, "request_no", ""),
        "request_type": getattr(getattr(request, "request_type", None), "value", ""),
        "absence_type": absence_type_code,
        "status": getattr(status, "value", status),
        "starts_on": getattr(request, "starts_on", None),
        "ends_on": getattr(request, "ends_on", None),
        "unit": getattr(unit, "value", unit),
        "days_count": getattr(request, "days_count", None),
        "hours_count": getattr(request, "hours_count", None),
        "version": getattr(request, "version", 0),
        "created_at": getattr(request, "created_at", None),
        "updated_at": getattr(request, "updated_at", None),
        "current_approver_user_id": getattr(request, "current_approver_user_id", None),
    }


def _absence_body(absence: object) -> dict[str, object]:
    status = getattr(absence, "status", None)
    return {
        "id": str(getattr(absence, "id", "")),
        "status": getattr(status, "value", status),
        "starts_on": getattr(absence, "starts_on", None),
        "ends_on": getattr(absence, "ends_on", None),
        "days_count": getattr(absence, "days_count", None),
        "working_days_count": getattr(absence, "working_days_count", None),
        "coverage_alert": getattr(absence, "coverage_alert", False),
        "pay_split": getattr(absence, "pay_split", None),
    }


class ReadRequestDetail:
    """One request with its stored trace and materialized absence, for the result panel."""

    def __init__(
        self,
        uow_factory: RequestUnitOfWorkFactory,
        *,
        clock: Clock,
        policies: PolicyCatalogue,
    ) -> None:
        self._uow_factory = uow_factory
        self._clock = clock
        self._policies = policies

    def execute(
        self,
        *,
        actor_user_id: UUID,
        request_id: UUID,
        request_id_header: str | None = None,
        self_only: bool = False,
    ) -> RequestDetailView:
        now = self._clock.now()
        with self._uow_factory() as uow:
            profile = uow.directory.load_profile(actor_user_id, now=now)
            if profile is None:
                raise AuthenticationFailed("authentication_required")
            if not profile.is_active:
                raise AuthenticationFailed("user_disabled", status=403)
            request = uow.requests.get(request_id)
            if request is None:
                raise AuthorizationDenied("not_found", status=404)
            if not _can_read_request(profile, request, uow, self_only=self_only):
                raise AuthorizationDenied("not_found", status=404)
            absence_type_code = None
            absence_type_id = getattr(request, "absence_type_id", None)
            if absence_type_id is not None:
                absence_type = uow.request_read.absence_type(
                    profile.organization_id, absence_type_id
                )
                absence_type_code = absence_type.code.value if absence_type is not None else None
            trace = uow.traces.latest_for_request(request.id)
            absence = uow.absences.get_by_request(request.id)
            uow.audit.append(
                AuditRecord(
                    organization_id=profile.organization_id,
                    action="request.read",
                    entity_type="request",
                    actor_type="user",
                    actor_user_id=profile.user_id,
                    actor_role=profile.primary_role_code,
                    occurred_at=now,
                    entity_id=request.id,
                    outcome="success",
                    request_id=request_id_header,
                )
            )
            body = _request_body(request, absence_type_code)
            absence_view = _absence_body(absence) if absence is not None else None
            uow.commit()
        return RequestDetailView(request=body, trace=trace, absence=absence_view)


class ReadMyCalendar:
    """Month grid with the employee's absences and the public-holiday calendar."""

    def __init__(self, uow_factory: RequestUnitOfWorkFactory, *, clock: Clock) -> None:
        self._uow_factory = uow_factory
        self._clock = clock

    def execute(
        self,
        *,
        actor_user_id: UUID,
        year: int,
        month: int,
        locale: str = "ru",
        request_id: str | None = None,
    ) -> CalendarView:
        if not 1 <= month <= 12:
            raise AuthorizationDenied("invalid_month", status=422)
        now = self._clock.now()
        with self._uow_factory() as uow:
            profile = uow.directory.load_profile(actor_user_id, now=now)
            if profile is None:
                raise AuthenticationFailed("authentication_required")
            if not profile.is_active:
                raise AuthenticationFailed("user_disabled", status=403)
            if profile.employee_id is None:
                raise AuthorizationDenied("not_found", status=404)
            first = date(year, month, 1)
            next_month = date(year + (month == 12), (month % 12) + 1, 1)
            last = next_month - timedelta(days=1)
            absences = uow.request_read.absences(profile.employee_id, starts_on=first, ends_on=last)
            calendar = uow.request_read.calendar(profile.organization_id, year)
            uow.audit.append(
                AuditRecord(
                    organization_id=profile.organization_id,
                    action="read_access_self",
                    entity_type="calendar",
                    actor_type="user",
                    actor_user_id=profile.user_id,
                    actor_role=profile.primary_role_code,
                    occurred_at=now,
                    outcome="success",
                    request_id=request_id,
                )
            )
            uow.commit()
        return _month_view(
            year=year,
            month=month,
            first=first,
            last=last,
            absences=absences,
            calendar=calendar,
            today=now.date(),
            locale=locale,
        )


class ReadTeamCalendar:
    """Team heatmap for the manager's org-unit subtree."""

    def __init__(self, uow_factory: RequestUnitOfWorkFactory, *, clock: Clock) -> None:
        self._uow_factory = uow_factory
        self._clock = clock

    def execute(
        self,
        *,
        actor_user_id: UUID,
        year: int | None = None,
        month: int | None = None,
        locale: str = "ru",
        request_id: str | None = None,
    ) -> CalendarView:
        now = self._clock.now()
        today = now.date()
        target = date(year or today.year, month or today.month, 1)
        with self._uow_factory() as uow:
            profile = uow.directory.load_profile(actor_user_id, now=now)
            if profile is None:
                raise AuthenticationFailed("authentication_required")
            if not profile.is_active:
                raise AuthenticationFailed("user_disabled", status=403)
            if not profile.org_unit_ids or not ({"manager", "director"} & set(profile.role_codes)):
                raise AuthorizationDenied("forbidden", status=403)
            subtree = uow.directory.subtree_unit_ids(profile.org_unit_ids[0])
            first = target
            next_month = date(target.year + (target.month == 12), (target.month % 12) + 1, 1)
            last = next_month - timedelta(days=1)
            team = uow.calendar_read.team_absences(
                org_unit_ids=subtree,
                starts_on=first - timedelta(days=7),
                ends_on=last + timedelta(days=7),
            )
            calendar = uow.request_read.calendar(profile.organization_id, target.year)
            threshold = uow.calendar_read.coverage_threshold(subtree)
            team_size = uow.calendar_read.team_size(subtree)
            uow.audit.append(
                AuditRecord(
                    organization_id=profile.organization_id,
                    action="read_access_team",
                    entity_type="calendar",
                    actor_type="user",
                    actor_user_id=profile.user_id,
                    actor_role=profile.primary_role_code,
                    occurred_at=now,
                    outcome="success",
                    request_id=request_id,
                )
            )
            uow.commit()
        return _team_month_view(
            target=target,
            last=last,
            team=team,
            calendar=calendar,
            today=today,
            locale=locale,
            threshold=threshold,
            team_size=team_size,
        )


def _weekday_labels(locale: str) -> tuple[str, ...]:
    monday = date(2026, 1, 5)
    tag = formatting_locale(locale)
    return tuple(
        format_date(monday + timedelta(days=index), format="EEE", locale=tag) for index in range(7)
    )


def _month_view(
    *,
    year: int,
    month: int,
    first: date,
    last: date,
    absences: tuple[AbsenceInterval, ...],
    calendar: HolidayCalendar | None,
    today: date,
    locale: str,
) -> CalendarView:
    start = first - timedelta(days=first.weekday())
    end = last + timedelta(days=(6 - last.weekday()))
    weeks: list[CalendarWeek] = []
    day = start
    while day <= end:
        monday = day
        days: list[CalendarDay] = []
        for _ in range(7):
            covering = tuple(
                {
                    "id": str(interval.id),
                    "absence_type": interval.absence_type.value,
                    "status": interval.status.value,
                }
                for interval in absences
                if interval.period.starts_on <= day <= interval.period.ends_on
            )
            days.append(_day(day, month, today, calendar, covering))
            day += timedelta(days=1)
        weeks.append(CalendarWeek(number=monday.isocalendar().week, days=tuple(days)))
    return CalendarView(
        year=year,
        month=month,
        weeks=tuple(weeks),
        weekday_labels=_weekday_labels(locale),
        holiday_count=sum(
            1 for week in weeks for item in week.days if item.in_month and item.is_holiday
        ),
        absence_count=sum(
            1
            for interval in absences
            if interval.period.starts_on <= last and interval.period.ends_on >= first
        ),
    )


def _team_month_view(
    *,
    target: date,
    last: date,
    team: tuple[TeamAbsence, ...],
    calendar: HolidayCalendar | None,
    today: date,
    locale: str,
    threshold: int,
    team_size: int,
) -> CalendarView:
    start = target - timedelta(days=target.weekday())
    end = last + timedelta(days=(6 - last.weekday()))
    weeks: list[CalendarWeek] = []
    day = start
    while day <= end:
        days: list[CalendarDay] = []
        for _ in range(7):
            covering = tuple(
                {
                    "absence_type": item.absence_type,
                    "status": item.status,
                }
                for item in team
                if item.starts_on <= day <= item.ends_on
            )
            days.append(
                _day(
                    day,
                    target.month,
                    today,
                    calendar,
                    covering,
                    below_coverage=(
                        threshold > 0
                        and not (calendar is not None and calendar.is_non_working(day))
                        and team_size - len(covering) < threshold
                    ),
                )
            )
            day += timedelta(days=1)
        weeks.append(
            CalendarWeek(number=(day - timedelta(days=7)).isocalendar().week, days=tuple(days))
        )
    return CalendarView(
        year=target.year,
        month=target.month,
        weeks=tuple(weeks),
        weekday_labels=_weekday_labels(locale),
        holiday_count=sum(
            1 for week in weeks for item in week.days if item.in_month and item.is_holiday
        ),
        absence_count=len(team),
        threshold=threshold,
    )


def _day(
    day: date,
    month: int,
    today: date,
    calendar: HolidayCalendar | None,
    covering: tuple[Mapping[str, object], ...],
    *,
    below_coverage: bool = False,
) -> CalendarDay:
    return CalendarDay(
        day=day,
        in_month=day.month == month,
        is_today=day == today,
        is_weekend=day.weekday() >= 5,
        is_holiday=bool(calendar is not None and calendar.is_non_working(day)),
        is_hram=bool(calendar is not None and calendar.hram == day),
        absences=covering,
        heat=len(covering),
        below_coverage=below_coverage,
    )
