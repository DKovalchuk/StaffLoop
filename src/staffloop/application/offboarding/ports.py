"""Ports for the T09 offboarding use cases.

The application layer owns the orchestration; concrete SQL adapters live in
``infrastructure`` and are assembled in ``bootstrap``. The unit of work exposes only the
repositories these four use cases need.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from typing import Protocol
from uuid import UUID

from staffloop.application.absences.ports import RequestReadModel
from staffloop.application.documents.generation import DocumentRepository
from staffloop.application.ports.hiring import EmployeeRepository
from staffloop.application.ports.identity import (
    AccessDirectory,
    AgentTokenRepository,
    SessionRepository,
    UserRepository,
)
from staffloop.application.ports.platform import AuditLog, EventLog, IdempotencyStore
from staffloop.domain.absences.balance import LeaveBalance
from staffloop.domain.absences.request import Request
from staffloop.domain.offboarding.case import OffboardingCase
from staffloop.domain.offboarding.compensation import CompensationRule, LeaveBucket
from staffloop.domain.offboarding.notice import NoticeRule


@dataclass(frozen=True, slots=True)
class OffboardingMutation:
    """A completed idempotent mutation, replayable without re-executing the effect."""

    body: dict[str, object]
    status_code: int
    replayed: bool = False
    headers: Mapping[str, str] = field(default_factory=dict)


class OffboardingRepository(Protocol):
    def get(self, case_id: UUID) -> OffboardingCase | None: ...

    def active_for_employee(self, employee_id: UUID) -> OffboardingCase | None: ...

    def add(self, case: OffboardingCase) -> None: ...

    def save(self, case: OffboardingCase, *, expected_version: int) -> None: ...

    def list_for_organization(
        self,
        organization_id: UUID,
        *,
        statuses: Sequence[str] | None = None,
        employee_id: UUID | None = None,
        page: int = 1,
        page_size: int = 20,
    ) -> tuple[OffboardingCase, ...]: ...

    def count_for_organization(
        self,
        organization_id: UUID,
        *,
        statuses: Sequence[str] | None = None,
        employee_id: UUID | None = None,
    ) -> int: ...

    def next_case_no(self, *, organization_id: UUID, year: int) -> str: ...

    def due_for_processing(self, *, on_date: date) -> tuple[OffboardingCase, ...]: ...

    def pending_request_count(self, employee_id: UUID) -> int: ...

    def user_for_employee(self, employee_id: UUID) -> UUID | None: ...

    def annual_leave_buckets(self, employee_id: UUID) -> tuple[LeaveBucket, ...]: ...


class NoticeRuleRepository(Protocol):
    def list_active(self, organization_id: UUID) -> tuple[NoticeRule, ...]: ...


class CompensationRuleRepository(Protocol):
    def get_unused_leave(
        self, organization_id: UUID, *, on_date: date
    ) -> CompensationRule | None: ...


class BalanceRepository(Protocol):
    def list_for_employee(self, employee_id: UUID) -> list[LeaveBalance]: ...

    def save(self, balance: LeaveBalance, *, expected_version: int) -> None: ...


class RequestRepository(Protocol):
    def get(self, request_id: UUID) -> Request | None: ...

    def add(self, request: Request) -> None: ...

    def save(self, request: Request, *, expected_version: int) -> None: ...

    def list_for_subject(
        self, employee_id: UUID, *, statuses: Sequence[str] | None = None
    ) -> tuple[Request, ...]: ...


class OffboardingReadModel(Protocol):
    def employee_names(self, employee_ids: Sequence[UUID]) -> Mapping[UUID, str]: ...

    def user_names(self, user_ids: Sequence[UUID]) -> Mapping[UUID, str]: ...


class OffboardingUnitOfWork(Protocol):
    """One transaction for the offboarding use cases."""

    offboarding: OffboardingRepository
    offboarding_read: OffboardingReadModel
    notice_rules: NoticeRuleRepository
    compensation_rules: CompensationRuleRepository
    agent_tokens: AgentTokenRepository
    employees: EmployeeRepository
    documents: DocumentRepository
    requests: RequestRepository
    balances: BalanceRepository
    users: UserRepository
    sessions: SessionRepository
    directory: AccessDirectory
    request_read: RequestReadModel
    audit: AuditLog
    events: EventLog
    idempotency: IdempotencyStore

    def __enter__(self) -> OffboardingUnitOfWork: ...

    def __exit__(self, exc_type: object, exc: object, traceback: object) -> bool | None: ...

    def commit(self) -> None: ...

    def rollback(self) -> None: ...


OffboardingUnitOfWorkFactory = Callable[[], OffboardingUnitOfWork]
