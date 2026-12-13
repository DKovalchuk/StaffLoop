"""Ports for the T06 request workflow.

The application layer owns the orchestration; this module declares only the reads and writes it
needs. Concrete SQL adapters live in ``infrastructure`` and are assembled in ``bootstrap``.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from typing import Protocol
from uuid import UUID

from staffloop.application.absences.cabinet_ports import CabinetReadModel, CalendarReadModel
from staffloop.application.ports.identity import AccessDirectory, AccessProfile
from staffloop.application.ports.platform import AuditLog, EventLog, IdempotencyStore
from staffloop.domain.absences.absence import Absence
from staffloop.domain.absences.absence_type import AbsenceType
from staffloop.domain.absences.accrual import AnnualAccrualRule
from staffloop.domain.absences.balance import LeaveBalance
from staffloop.domain.absences.request import Request
from staffloop.domain.availability.blackout import BlackoutPeriod
from staffloop.domain.availability.calendar import HolidayCalendar
from staffloop.domain.availability.coverage import (
    CoverageEmployee,
    CoverageRequirement,
    CoverageResult,
)
from staffloop.domain.availability.intervals import AbsenceInterval
from staffloop.domain.availability.schedule import WorkSchedule
from staffloop.domain.documents_notifications.notification import Notification
from staffloop.domain.documents_notifications.payroll import PayrollExportRow
from staffloop.domain.platform.outbox import DeadLetterEvent, OutboxEvent
from staffloop.domain.policy.approval import Delegation, Person, Requester
from staffloop.domain.policy.document import PolicyDocument
from staffloop.domain.policy.trace import DecisionTrace


@dataclass(frozen=True, slots=True)
class EmployeeSnapshot:
    """The employee / contract / schedule projection used to assemble policy facts."""

    employee_id: UUID
    user_id: UUID | None
    organization_id: UUID
    org_unit_id: UUID
    org_unit_path: tuple[UUID, ...]
    role: str
    status: str
    hire_date: date
    probation_end_date: date | None
    fte: Decimal
    manager_employee_id: UUID | None
    contract_starts_on: date
    contract_ends_on: date | None
    last_working_day: date | None
    schedule: WorkSchedule


@dataclass(frozen=True, slots=True)
class AnnualPart:
    """One annual-leave part in the leave year, for the split rule."""

    starts_on: date
    ends_on: date
    charged_days: Decimal


@dataclass(frozen=True, slots=True)
class ApprovalData:
    """Inputs for the pre-rule SoD/delegation resolver."""

    requester: Requester
    people: Mapping[str, Person]
    delegations: tuple[Delegation, ...]
    director_id: str | None
    owner_id: str | None
    employee_user_ids: Mapping[str, UUID]


@dataclass(frozen=True, slots=True)
class CoverageContext:
    """Everything the coverage and alternatives engines need for one request."""

    requirements: tuple[CoverageRequirement, ...]
    employees: tuple[CoverageEmployee, ...]
    absences: tuple[AbsenceInterval, ...]
    result: CoverageResult


@dataclass(frozen=True, slots=True)
class RequestReadModelData:
    """One frozen read of the mutable inputs for an evaluation."""

    employee: EmployeeSnapshot
    absence_type: AbsenceType
    calendars: Mapping[int, HolidayCalendar]
    balance: LeaveBalance | None
    absences: tuple[AbsenceInterval, ...]
    coverage: CoverageContext
    blackouts: tuple[BlackoutPeriod, ...]
    annual_parts: tuple[AnnualPart, ...]
    sick_used_by_year: Mapping[int, Decimal]
    approval: ApprovalData
    locale: str = "ru"


class RequestReadModel(Protocol):
    """All reads the fact assembler needs; no write method."""

    def employee_snapshot(self, employee_id: UUID, *, on_date: date) -> EmployeeSnapshot | None: ...

    def absence_type(self, organization_id: UUID, absence_type_id: UUID) -> AbsenceType | None: ...

    def employee_for_user(self, user_id: UUID) -> UUID | None: ...

    def user_locale(self, user_id: UUID) -> str: ...

    def calendar(self, organization_id: UUID, year: int) -> HolidayCalendar | None: ...

    def balance(
        self, employee_id: UUID, absence_type_id: UUID, period_year: int
    ) -> LeaveBalance | None: ...

    def annual_accrual_rule(
        self, organization_id: UUID, absence_type_id: UUID, *, on_date: date
    ) -> AnnualAccrualRule | None: ...

    def absences(
        self, employee_id: UUID, *, starts_on: date, ends_on: date
    ) -> tuple[AbsenceInterval, ...]: ...

    def coverage(
        self,
        *,
        employee: EmployeeSnapshot,
        calendar: HolidayCalendar,
        absence_type: str,
        starts_on: date,
        ends_on: date,
        unit: str,
        charged_amount: Decimal,
    ) -> CoverageContext: ...

    def blackouts(
        self, *, employee: EmployeeSnapshot, starts_on: date, ends_on: date
    ) -> tuple[BlackoutPeriod, ...]: ...

    def annual_parts(self, employee_id: UUID, year: int) -> tuple[AnnualPart, ...]: ...

    def sick_used_by_year(
        self, employee_id: UUID, years: Sequence[int]
    ) -> Mapping[int, Decimal]: ...

    def approval_data(
        self,
        *,
        organization_id: UUID,
        requester_employee_id: UUID,
        on_date: date,
        absence_type: str,
        now: datetime,
    ) -> ApprovalData: ...

    def policy_row_id(self, policy_code: str, version: int) -> UUID | None: ...

    def absence_type_id(self, organization_id: UUID, code: str) -> UUID | None: ...

    def policy_rules(self, policy_code: str, version: int) -> tuple[Mapping[str, object], ...]: ...

    def documents_exist(self, organization_id: UUID, document_ids: Sequence[UUID]) -> bool: ...


class PolicyCatalogue(Protocol):
    """Immutable effective-dated policy documents (config-backed in T06)."""

    def documents(self) -> tuple[PolicyDocument, ...]: ...


class RequestRepository(Protocol):
    def add(self, request: Request) -> None: ...

    def save(self, request: Request, *, expected_version: int) -> None: ...

    def get(self, request_id: UUID) -> Request | None: ...

    def list_for_requester(
        self, user_id: UUID, *, statuses: Sequence[str] | None = None
    ) -> tuple[Request, ...]: ...

    def list_for_approver(
        self, user_id: UUID, *, statuses: Sequence[str] | None = None
    ) -> tuple[Request, ...]: ...

    def list_for_veto(
        self,
        organization_id: UUID,
        *,
        org_unit_ids: Sequence[UUID],
        now: datetime,
    ) -> tuple[Request, ...]: ...


class DecisionTraceRepository(Protocol):
    def add(
        self,
        trace: DecisionTrace,
        *,
        organization_id: UUID,
        policy_row_id: UUID,
        actor_user_id: UUID | None,
        correlation_id: UUID | None,
    ) -> UUID: ...

    def latest_for_request(self, request_id: UUID) -> Mapping[str, object] | None: ...

    def list_for_request(self, request_id: UUID) -> tuple[Mapping[str, object], ...]: ...


class OutboxRepository(Protocol):
    def add(self, event: OutboxEvent) -> None: ...

    def claim_due(
        self, *, worker: str, now: datetime, batch_size: int
    ) -> tuple[OutboxEvent, ...]: ...

    def save(self, event: OutboxEvent) -> None: ...

    def add_dead_letter(self, letter: DeadLetterEvent) -> None: ...

    def list_dead_letters(self, organization_id: UUID) -> tuple[DeadLetterEvent, ...]: ...


class NotificationRepository(Protocol):
    def add(self, notification: Notification) -> None: ...

    def save(self, notification: Notification) -> None: ...

    def get(self, notification_id: UUID) -> Notification | None: ...

    def list_for_recipient(self, user_id: UUID, *, limit: int = 50) -> tuple[Notification, ...]: ...


class PayrollRepository(Protocol):
    def add_many(self, rows: Sequence[PayrollExportRow]) -> None: ...


class AbsenceRepository(Protocol):
    def add(self, absence: Absence) -> None: ...

    def get_by_request(self, request_id: UUID) -> Absence | None: ...

    def save(self, absence: Absence, *, expected_version: int) -> None: ...


class BalanceRepository(Protocol):
    def save(self, balance: LeaveBalance, *, expected_version: int) -> None: ...


class AbsenceTypeRepository(Protocol):
    def get_by_code(self, organization_id: UUID, code: str) -> AbsenceType | None: ...

    def list_for_organization(self, organization_id: UUID) -> list[AbsenceType]: ...


class RequestUnitOfWork(Protocol):
    """One transaction for the request workflow."""

    requests: RequestRepository
    traces: DecisionTraceRepository
    outbox: OutboxRepository
    notifications: NotificationRepository
    payroll: PayrollRepository
    absences: AbsenceRepository
    balances: BalanceRepository
    absence_types: AbsenceTypeRepository
    request_read: RequestReadModel
    cabinet_read: CabinetReadModel
    calendar_read: CalendarReadModel
    audit: AuditLog
    events: EventLog
    idempotency: IdempotencyStore
    directory: AccessDirectory

    def __enter__(self) -> RequestUnitOfWork: ...

    def __exit__(self, exc_type: object, exc: object, traceback: object) -> bool | None: ...

    def commit(self) -> None: ...

    def rollback(self) -> None: ...


RequestUnitOfWorkFactory = Callable[[], RequestUnitOfWork]


@dataclass(frozen=True, slots=True)
class MutationResult:
    """A completed idempotent mutation, replayable without re-executing the effect."""

    body: dict[str, object]
    status_code: int
    replayed: bool = False
    headers: Mapping[str, str] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class RequestView:
    """Serializable request projection for the API."""

    id: UUID
    request_no: str
    request_type: str
    subject_employee_id: UUID
    requested_by_user_id: UUID
    org_unit_id: UUID
    status: str
    absence_type: str | None
    starts_on: date | None
    ends_on: date | None
    unit: str | None
    days_count: Decimal | None
    hours_count: Decimal | None
    current_approver_user_id: UUID | None
    policy_id: str | None
    policy_version: int | None
    decision_trace_id: UUID | None
    absence_id: UUID | None
    version: int
    created_at: datetime
    updated_at: datetime


class RequestAccessError(Exception):
    """The authenticated user may not read or act on the request."""


@dataclass(frozen=True, slots=True)
class AccessContext:
    """Resolved actor for the workflow boundary."""

    profile: AccessProfile
    now: datetime
    request_id: str | None = None


__all__ = [
    "AccessContext",
    "AnnualPart",
    "ApprovalData",
    "CoverageContext",
    "DecisionTraceRepository",
    "EmployeeSnapshot",
    "MutationResult",
    "NotificationRepository",
    "OutboxRepository",
    "PayrollRepository",
    "PolicyCatalogue",
    "RequestAccessError",
    "RequestReadModel",
    "RequestReadModelData",
    "RequestRepository",
    "RequestUnitOfWork",
    "RequestUnitOfWorkFactory",
    "RequestView",
]
