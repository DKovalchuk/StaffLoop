"""Scheduled date-X revocation, termination and archive (AC-05, AC-06).

The processor is the audited system action behind the SPEC/04 ``internal_scheduler``
transitions. It is idempotent by state: a settled case becomes terminated once, a terminated
case becomes archived once. It never guesses: a case that is not settled stays open.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any
from uuid import UUID

from staffloop.application.offboarding.common import termination_reason_for
from staffloop.application.offboarding.ports import (
    OffboardingUnitOfWork,
    OffboardingUnitOfWorkFactory,
)
from staffloop.application.offboarding.revocation import (
    cancel_pending_requests,
    revoke_access,
)
from staffloop.application.ports.identity import ApplicationError
from staffloop.core.clock import Clock
from staffloop.domain.offboarding.case import OffboardingCase
from staffloop.domain.offboarding.enums import OffboardingStatus, TaskType
from staffloop.domain.people.employee import Employee
from staffloop.domain.platform.audit import AuditRecord
from staffloop.domain.shared.entity import AggregateRoot


class ProcessOffboarding:
    """One scheduler pass over cases whose last working day has arrived."""

    def __init__(self, uow_factory: OffboardingUnitOfWorkFactory, *, clock: Clock) -> None:
        self._uow_factory = uow_factory
        self._clock = clock

    def execute(
        self, *, on_date: date | None = None, request_id: str | None = None
    ) -> dict[str, int]:
        now = self._clock.now()
        target_date = on_date or now.date()
        report = _MutableReport()
        with self._uow_factory() as uow:
            for case in uow.offboarding.due_for_processing(on_date=target_date):
                if case.status is OffboardingStatus.SETTLED:
                    self._terminate(uow, case, now=now, request_id=request_id, report=report)
                elif case.status is OffboardingStatus.TERMINATED:
                    self._archive(uow, case, now=now, request_id=request_id, report=report)
            uow.commit()
        return report.as_dict()

    def _terminate(
        self,
        uow: OffboardingUnitOfWork,
        case: OffboardingCase,
        *,
        now: datetime,
        request_id: str | None,
        report: _MutableReport,
    ) -> None:
        employee = uow.employees.get(case.employee_id)
        if employee is None:
            raise ApplicationError("not_found", status=404)
        last_working_day = case.last_working_day or now.date()
        before_version = case.version
        user_id = uow.offboarding.user_for_employee(case.employee_id)
        disabled = 0
        revoked = 0
        if user_id is not None:
            disabled, revoked = revoke_access(
                uow, user_id, now=now, revoked_by_user_id=case.initiated_by_user_id
            )
        cancelled = cancel_pending_requests(uow, case.employee_id, now=now)
        case.auto_complete_task(TaskType.OTHER, now=now, actor_user_id=None)
        case.auto_complete_task(TaskType.ACCESS_REVOCATION, now=now, actor_user_id=None)
        if employee.status.value == "leaving":
            loaded_employee_version = employee.version
            employee.terminate(
                now=now,
                on=last_working_day,
                reason=termination_reason_for(case.reason),
            )
            uow.employees.save(employee, expected_version=loaded_employee_version)
        case.terminate(now=now, on=last_working_day)
        uow.offboarding.save(case, expected_version=before_version)
        self._audit_system(
            uow,
            organization_id=case.organization_id,
            now=now,
            action="offboarding.terminate",
            entity_type="offboarding_case",
            entity_id=case.id,
            after_state={
                "employee_id": str(case.employee_id),
                "last_working_day": last_working_day.isoformat(),
                "sessions_revoked": user_id is not None,
                "agent_tokens_revoked": revoked,
                "pending_requests_cancelled": cancelled,
            },
            request_id=request_id,
        )
        _publish_all(uow, case, employee, organization_id=case.organization_id)
        report.terminated += 1
        report.requests_cancelled += cancelled
        report.users_disabled += disabled
        report.tokens_revoked += revoked

    def _archive(
        self,
        uow: OffboardingUnitOfWork,
        case: OffboardingCase,
        *,
        now: datetime,
        request_id: str | None,
        report: _MutableReport,
    ) -> None:
        if case.pending_task_count:
            return
        employee = uow.employees.get(case.employee_id)
        if employee is None:
            raise ApplicationError("not_found", status=404)
        before_version = case.version
        if employee.status.value == "terminated":
            loaded_employee_version = employee.version
            employee.archive_as_alumni(now=now)
            uow.employees.save(employee, expected_version=loaded_employee_version)
        case.archive(now=now)
        uow.offboarding.save(case, expected_version=before_version)
        self._audit_system(
            uow,
            organization_id=case.organization_id,
            now=now,
            action="offboarding.archive",
            entity_type="offboarding_case",
            entity_id=case.id,
            after_state={"employee_id": str(case.employee_id), "status": case.status.value},
            request_id=request_id,
        )
        _publish_all(uow, case, employee, organization_id=case.organization_id)
        report.archived += 1

    @staticmethod
    def _audit_system(
        uow: OffboardingUnitOfWork,
        *,
        organization_id: UUID,
        now: datetime,
        action: str,
        entity_type: str,
        entity_id: UUID,
        after_state: dict[str, object],
        request_id: str | None,
    ) -> None:
        uow.audit.append(
            AuditRecord(
                organization_id=organization_id,
                action=action,
                entity_type=entity_type,
                actor_type="system",
                actor_user_id=None,
                occurred_at=now,
                entity_id=entity_id,
                after_state=after_state,
                outcome="success",
                request_id=request_id,
            )
        )


class _MutableReport:
    def __init__(self) -> None:
        self.terminated = 0
        self.archived = 0
        self.requests_cancelled = 0
        self.users_disabled = 0
        self.tokens_revoked = 0

    def as_dict(self) -> dict[str, int]:
        return {
            "terminated": self.terminated,
            "archived": self.archived,
            "requests_cancelled": self.requests_cancelled,
            "users_disabled": self.users_disabled,
            "tokens_revoked": self.tokens_revoked,
        }


def _publish(
    uow: OffboardingUnitOfWork,
    aggregate: AggregateRoot[Any],
    *,
    organization_id: UUID,
) -> None:
    for event in aggregate.pull_events():
        uow.events.append(event, organization_id=organization_id)


def _publish_all(
    uow: OffboardingUnitOfWork,
    case: OffboardingCase,
    employee: Employee,
    *,
    organization_id: UUID,
) -> None:
    _publish(uow, case, organization_id=organization_id)
    _publish(uow, employee, organization_id=organization_id)
