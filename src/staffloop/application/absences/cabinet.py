"""Employee cabinet read model and use case (SPEC/05_UI.md P02, T07).

The page renders application verdicts; it never recomputes a balance. This module owns the
single read that the cabinet needs so the template receives one immutable view model.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date, timedelta
from decimal import Decimal
from uuid import UUID

from staffloop.application.absences.cabinet_ports import (
    CabinetAbsence,
    CabinetBalance,
    CabinetIdentity,
    CabinetView,
)
from staffloop.application.absences.ports import (
    PolicyCatalogue,
    RequestUnitOfWork,
    RequestUnitOfWorkFactory,
)
from staffloop.application.ports.identity import AuthenticationFailed
from staffloop.core.clock import Clock
from staffloop.domain.platform.audit import AuditRecord

CABINET_WINDOW_DAYS = 120
DEFAULT_SICK_EPISODE_DAYS = 5
DEFAULT_SICK_YEAR_CAP = 15


class ReadCabinet:
    """Compose the cabinet view from one transaction's read models."""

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

    def execute(self, *, actor_user_id: UUID, request_id: str | None = None) -> CabinetView:
        now = self._clock.now()
        today = now.date()
        with self._uow_factory() as uow:
            profile = uow.directory.load_profile(actor_user_id, now=now)
            if profile is None:
                raise AuthenticationFailed("authentication_required")
            if not profile.is_active:
                raise AuthenticationFailed("user_disabled", status=403)
            identity = uow.cabinet_read.identity(profile.user_id)
            if identity is None:
                identity = CabinetIdentity(
                    employee_id=None,
                    display_name=profile.display_name,
                    email=profile.email,
                    position=None,
                    org_unit=None,
                    manager_name=None,
                    contract_type=None,
                    term_type=None,
                    hire_date=None,
                    probation_end_date=None,
                    employee_no=None,
                    has_employee_record=False,
                )
            requests = uow.requests.list_for_requester(profile.user_id)
            counts = _status_counts(requests)
            last_requests = tuple(
                _request_row(request, uow.traces.latest_for_request(request.id))
                for request in sorted(requests, key=lambda item: item.created_at, reverse=True)[:3]
            )
            balances: tuple[CabinetBalance, ...] = ()
            upcoming: tuple[CabinetAbsence, ...] = ()
            sick_used = Decimal("0")
            sick_episodes = 0
            episode_days, year_cap = _sick_caps(self._policies, today)
            if profile.employee_id is not None:
                balances = uow.cabinet_read.balances(profile.employee_id, today.year)
                upcoming = self._upcoming(uow, profile.employee_id, today)
                sick_used = _decimal(
                    uow.request_read.sick_used_by_year(profile.employee_id, [today.year]).get(
                        today.year, 0
                    )
                )
                sick_episodes = sum(
                    1
                    for interval in uow.request_read.absences(
                        profile.employee_id,
                        starts_on=date(today.year, 1, 1),
                        ends_on=date(today.year, 12, 31),
                    )
                    if interval.absence_type.value == "sick"
                )
            uow.audit.append(
                AuditRecord(
                    organization_id=profile.organization_id,
                    action="read_access_self",
                    entity_type="cabinet",
                    actor_type="user",
                    actor_user_id=profile.user_id,
                    actor_role=profile.primary_role_code,
                    occurred_at=now,
                    outcome="success",
                    request_id=request_id,
                )
            )
            uow.commit()
        return CabinetView(
            identity=identity,
            balances=balances,
            sick_used_days=sick_used,
            sick_episodes=sick_episodes,
            sick_year_cap=year_cap,
            sick_episode_days=episode_days,
            upcoming=upcoming,
            requests=last_requests,
            request_total=len(requests),
            request_counts=counts,
        )

    def _upcoming(
        self, uow: RequestUnitOfWork, employee_id: UUID, today: date
    ) -> tuple[CabinetAbsence, ...]:
        intervals = uow.request_read.absences(
            employee_id,
            starts_on=today,
            ends_on=today + timedelta(days=CABINET_WINDOW_DAYS),
        )
        rows = [
            CabinetAbsence(
                id=interval.id,
                absence_type=interval.absence_type.value,
                starts_on=interval.period.starts_on,
                ends_on=interval.period.ends_on,
                status=interval.status.value,
                days_count=Decimal(interval.period.days),
            )
            for interval in intervals
            if interval.status.value in {"planned", "active"}
        ]
        return tuple(rows[:3])


def _decimal(value: object) -> Decimal:
    return value if isinstance(value, Decimal) else Decimal(str(value or 0))


def _sick_caps(policies: PolicyCatalogue, today: date) -> tuple[int, int]:
    documents = [
        item
        for item in policies.documents()
        if item.effective_from <= today
        and (item.effective_to is None or today <= item.effective_to)
    ]
    document = max(documents, key=lambda item: item.version) if documents else None
    constants = document.constants if document is not None else {}
    episode = _int_constant(
        constants.get("sick_employer_first_calendar_days_per_episode", DEFAULT_SICK_EPISODE_DAYS),
        DEFAULT_SICK_EPISODE_DAYS,
    )
    cap = _int_constant(
        constants.get("sick_employer_max_calendar_days_per_year", DEFAULT_SICK_YEAR_CAP),
        DEFAULT_SICK_YEAR_CAP,
    )
    return episode, cap


def _int_constant(value: object, default: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int | float | str):
        return default
    return int(value)


def _status_counts(requests: tuple[object, ...]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for request in requests:
        status = getattr(request, "status", None)
        code = getattr(status, "value", None) or str(status)
        counts[code] = counts.get(code, 0) + 1
    return counts


def _request_row(request: object, trace: Mapping[str, object] | None) -> Mapping[str, object]:
    status = getattr(request, "status", None)
    return {
        "id": str(getattr(request, "id", "")),
        "request_no": getattr(request, "request_no", ""),
        "request_type": getattr(getattr(request, "request_type", None), "value", ""),
        "status": getattr(status, "value", status),
        "starts_on": getattr(request, "starts_on", None),
        "ends_on": getattr(request, "ends_on", None),
        "days_count": getattr(request, "days_count", None),
        "created_at": getattr(request, "created_at", None),
        "decision_trace_id": trace.get("trace_id") if trace else None,
    }
