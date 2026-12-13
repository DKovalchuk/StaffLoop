"""Cabinet view data and the read port (T07 P02).

Kept separate from the use case so the request ports can depend on the cabinet port without
importing the use case itself.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Protocol
from uuid import UUID


@dataclass(frozen=True, slots=True)
class CabinetIdentity:
    """The employee strip. Fields are optional because operator roles have no employee."""

    employee_id: UUID | None
    display_name: str
    email: str
    position: str | None
    org_unit: str | None
    manager_name: str | None
    contract_type: str | None
    term_type: str | None
    hire_date: date | None
    probation_end_date: date | None
    employee_no: str | None
    has_employee_record: bool


@dataclass(frozen=True, slots=True)
class CabinetBalance:
    code: str
    unit: str
    period_year: int
    entitlement: Decimal
    used: Decimal
    pending: Decimal
    available: Decimal


@dataclass(frozen=True, slots=True)
class CabinetAbsence:
    id: UUID
    absence_type: str
    starts_on: date
    ends_on: date
    status: str
    days_count: Decimal | None


@dataclass(frozen=True, slots=True)
class CabinetView:
    identity: CabinetIdentity
    balances: tuple[CabinetBalance, ...]
    sick_used_days: Decimal
    sick_episodes: int
    sick_year_cap: int
    sick_episode_days: int
    upcoming: tuple[CabinetAbsence, ...]
    requests: tuple[Mapping[str, object], ...]
    request_total: int
    request_counts: Mapping[str, int]


class CabinetReadModel(Protocol):
    """Read-only queries for the employee cabinet."""

    def identity(self, user_id: UUID) -> CabinetIdentity | None: ...

    def balances(self, employee_id: UUID, year: int) -> tuple[CabinetBalance, ...]: ...


@dataclass(frozen=True, slots=True)
class TeamAbsence:
    employee_id: UUID
    employee_name: str
    absence_type: str
    status: str
    starts_on: date
    ends_on: date


class CalendarReadModel(Protocol):
    """Team-wide absences and the coverage threshold for a manager subtree."""

    def team_absences(
        self, *, org_unit_ids: tuple[UUID, ...], starts_on: date, ends_on: date
    ) -> tuple[TeamAbsence, ...]: ...

    def coverage_threshold(self, org_unit_ids: tuple[UUID, ...]) -> int: ...

    def team_size(self, org_unit_ids: tuple[UUID, ...]) -> int: ...
