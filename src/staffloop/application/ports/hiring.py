"""Ports for the hiring context.

The application layer depends on these repository protocols only; the SQLAlchemy adapters
live in ``infrastructure.db.repositories.hiring``. Read models for the interview slot search
are intentionally small: the engine consumes value objects, not ORM rows.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Protocol
from uuid import UUID

from staffloop.domain.availability.calendar import HolidayCalendar
from staffloop.domain.hiring.candidate import Candidate
from staffloop.domain.hiring.offer import Offer
from staffloop.domain.hiring.onboarding import OnboardingTask
from staffloop.domain.hiring.requisition import Requisition
from staffloop.domain.people.employee import Employee
from staffloop.domain.shared.value_objects import DateRange


@dataclass(frozen=True, slots=True)
class HiringOption:
    """One ``value``/``label`` pair for a server-rendered select."""

    value: str
    label: str


@dataclass(frozen=True, slots=True)
class RequisitionFormOptions:
    """Choices the F-08 wizard renders; they are read data, not a second rule source."""

    org_units: tuple[HiringOption, ...] = ()
    positions: tuple[HiringOption, ...] = ()
    managers: tuple[HiringOption, ...] = ()


@dataclass(frozen=True, slots=True)
class RequisitionSummary:
    """One requisition label plus its derived open state for the P08b board."""

    requisition_id: UUID
    title: str
    is_open: bool


class RequisitionRepository(Protocol):
    def get(self, requisition_id: UUID) -> Requisition | None: ...

    def add(self, requisition: Requisition) -> None: ...

    def save(self, requisition: Requisition, *, expected_version: int) -> None: ...

    def list_page(
        self,
        *,
        organization_id: UUID,
        org_unit_id: UUID | None = None,
        open_only: bool = False,
        page: int = 1,
        page_size: int = 20,
    ) -> tuple[list[Requisition], int]: ...

    def filled_counts(self, requisition_ids: list[UUID]) -> dict[UUID, int]: ...

    def candidate_counts(self, requisition_ids: list[UUID]) -> dict[UUID, int]: ...

    def form_options(self, *, organization_id: UUID) -> RequisitionFormOptions: ...

    def requisition_summaries(self, *, organization_id: UUID) -> tuple[RequisitionSummary, ...]: ...

    def next_code(self, *, organization_id: UUID, year: int) -> str: ...


class CandidateRepository(Protocol):
    def get(self, candidate_id: UUID) -> Candidate | None: ...

    def get_by_interview(self, interview_id: UUID) -> Candidate | None: ...

    def list_page(
        self,
        *,
        organization_id: UUID,
        requisition_id: UUID | None = None,
        candidate_id: UUID | None = None,
        status: str | None = None,
        query: str | None = None,
        page: int = 1,
        page_size: int = 20,
    ) -> tuple[list[Candidate], int]: ...

    def add(self, candidate: Candidate) -> None: ...

    def save(self, candidate: Candidate, *, expected_version: int) -> None: ...

    def hired_count(self, requisition_id: UUID) -> int: ...

    def status_counts(self, *, organization_id: UUID) -> dict[str, int]: ...

    def interviewer_options(self, *, organization_id: UUID) -> tuple[HiringOption, ...]: ...


class EmployeeRepository(Protocol):
    def get(self, employee_id: UUID) -> Employee | None: ...

    def add(self, employee: Employee) -> None: ...

    def save(self, employee: Employee, *, expected_version: int) -> None: ...


class OfferRepository(Protocol):
    def get(self, offer_id: UUID) -> Offer | None: ...

    def get_by_token_hash(self, token_hash: str) -> Offer | None: ...

    def active_for_candidate(self, candidate_id: UUID) -> Offer | None: ...

    def add(self, offer: Offer) -> None: ...

    def save(self, offer: Offer, *, expected_version: int) -> None: ...

    def next_offer_no(self, *, organization_id: UUID, year: int) -> str: ...


class OnboardingTaskRepository(Protocol):
    def add_many(self, tasks: tuple[OnboardingTask, ...]) -> None: ...

    def list_for_employee(self, employee_id: UUID) -> list[OnboardingTask]: ...


class HiringScheduling(Protocol):
    def employee_schedule_ids(self, employee_ids: tuple[UUID, ...]) -> dict[UUID, UUID]: ...

    def schedules(self, schedule_ids: tuple[UUID, ...]) -> dict[UUID, Any]: ...

    def busy_intervals(
        self, *, employee_ids: tuple[UUID, ...], window: DateRange
    ) -> tuple[Any, ...]: ...


class HireProvisioning(Protocol):
    def create_person(
        self,
        *,
        organization_id: UUID,
        first_name: str,
        last_name: str,
        email: str,
        phone: str | None,
        locale: str,
        now: datetime,
    ) -> UUID: ...

    def next_employee_no(self, *, organization_id: UUID) -> str: ...

    def next_contract_no(self, *, organization_id: UUID, year: int) -> str: ...

    def schedule(self, schedule_id: UUID) -> Any | None: ...

    def active_schedules(
        self, *, organization_id: UUID, fte: Decimal
    ) -> tuple[HiringOption, ...]: ...

    def org_unit_exists(self, *, organization_id: UUID, org_unit_id: UUID) -> bool: ...

    def position_exists(self, *, organization_id: UUID, position_id: UUID) -> bool: ...


class CalendarProvider(Protocol):
    """Load the country-year holiday calendar the slot engine consumes."""

    def __call__(self, year: int) -> HolidayCalendar: ...


class TokenFactory(Protocol):
    """Issue an opaque single-use token and its stored SHA-256 hash."""

    def issue(self) -> tuple[str, str]: ...


def contract_year(start: date) -> int:
    return start.year
