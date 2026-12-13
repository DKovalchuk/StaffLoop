"""SQLAlchemy repositories for offboarding cases, checklist tasks and rules."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date, datetime
from decimal import Decimal
from typing import Any, cast
from uuid import UUID

from sqlalchemy import func, insert, select, update
from sqlalchemy.engine import CursorResult
from sqlalchemy.orm import Session

from staffloop.domain.offboarding.case import OffboardingCase
from staffloop.domain.offboarding.compensation import CompensationRule, LeaveBucket
from staffloop.domain.offboarding.enums import OffboardingStatus
from staffloop.domain.offboarding.notice import NoticeRule
from staffloop.domain.offboarding.tasks import OffboardingTask
from staffloop.domain.shared.errors import ConcurrencyConflict
from staffloop.infrastructure.db.mappers.offboarding import (
    compensation_rule_to_domain,
    notice_rule_to_domain,
    offboarding_case_to_domain,
    offboarding_case_to_row,
    offboarding_task_to_row,
)
from staffloop.infrastructure.db.tables.absences import absence_types, leave_balances
from staffloop.infrastructure.db.tables.identity_access import agent_tokens, users
from staffloop.infrastructure.db.tables.lifecycle import (
    compensation_rules,
    lifecycle_tasks,
    notice_rules,
    offboarding_cases,
)
from staffloop.infrastructure.db.tables.people import employees
from staffloop.infrastructure.db.tables.requests import requests

ACTIVE_CASE_STATUSES = (
    OffboardingStatus.INITIATED.value,
    OffboardingStatus.NOTICE_RUNNING.value,
    OffboardingStatus.HANDOVER.value,
    OffboardingStatus.SETTLED.value,
    OffboardingStatus.TERMINATED.value,
)
PENDING_REQUEST_STATUSES = (
    "submitted",
    "pending_manager",
    "pending_director",
    "needs_doc",
    "approved",
)


class SqlOffboardingRepository:
    """Load and save the OffboardingCase aggregate with its checklist."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def get(self, case_id: UUID) -> OffboardingCase | None:
        row = self._session.execute(
            select(offboarding_cases).where(offboarding_cases.c.id == case_id)
        ).one_or_none()
        if row is None:
            return None
        return offboarding_case_to_domain(row, self._tasks([case_id]).get(case_id, []))

    def active_for_employee(self, employee_id: UUID) -> OffboardingCase | None:
        row = self._session.execute(
            select(offboarding_cases)
            .where(
                offboarding_cases.c.employee_id == employee_id,
                offboarding_cases.c.status.in_(ACTIVE_CASE_STATUSES),
            )
            .order_by(offboarding_cases.c.created_at.desc())
            .limit(1)
        ).one_or_none()
        if row is None:
            return None
        return offboarding_case_to_domain(row, self._tasks([row.id]).get(row.id, []))

    def add(self, case: OffboardingCase) -> None:
        self._session.execute(insert(offboarding_cases).values(**offboarding_case_to_row(case)))
        for task in case.tasks:
            self._session.execute(insert(lifecycle_tasks).values(**offboarding_task_to_row(task)))
        self._session.flush()

    def save(self, case: OffboardingCase, *, expected_version: int) -> None:
        values = offboarding_case_to_row(case)
        values.pop("id", None)
        values.pop("created_at", None)
        result = cast(
            "CursorResult[Any]",
            self._session.execute(
                update(offboarding_cases)
                .where(
                    offboarding_cases.c.id == case.id,
                    offboarding_cases.c.version == expected_version,
                )
                .values(**values)
            ),
        )
        if result.rowcount == 0:
            raise ConcurrencyConflict(
                "offboarding.version.stale",
                details={"case_id": str(case.id), "expected": expected_version},
            )
        for task in case.tasks:
            self._upsert_task(task)
        self._session.flush()

    def _upsert_task(self, task: OffboardingTask) -> None:
        values = offboarding_task_to_row(task)
        exists = self._session.execute(
            select(lifecycle_tasks.c.id).where(lifecycle_tasks.c.id == task.id)
        ).scalar_one_or_none()
        if exists is None:
            self._session.execute(insert(lifecycle_tasks).values(**values))
            return
        values.pop("id", None)
        values.pop("created_at", None)
        self._session.execute(
            update(lifecycle_tasks)
            .where(
                lifecycle_tasks.c.id == task.id,
                lifecycle_tasks.c.version <= task.version,
            )
            .values(**values)
        )

    def list_for_organization(
        self,
        organization_id: UUID,
        *,
        statuses: Sequence[str] | None = None,
        employee_id: UUID | None = None,
        page: int = 1,
        page_size: int = 20,
    ) -> tuple[OffboardingCase, ...]:
        statement = select(offboarding_cases).where(
            offboarding_cases.c.organization_id == organization_id
        )
        if statuses:
            statement = statement.where(offboarding_cases.c.status.in_(tuple(statuses)))
        if employee_id is not None:
            statement = statement.where(offboarding_cases.c.employee_id == employee_id)
        rows = self._session.execute(
            statement.order_by(offboarding_cases.c.initiated_at.desc(), offboarding_cases.c.id)
            .offset((page - 1) * page_size)
            .limit(page_size)
        ).all()
        tasks = self._tasks([row.id for row in rows])
        return tuple(offboarding_case_to_domain(row, tasks.get(row.id, [])) for row in rows)

    def count_for_organization(
        self,
        organization_id: UUID,
        *,
        statuses: Sequence[str] | None = None,
        employee_id: UUID | None = None,
    ) -> int:
        statement = (
            select(func.count())
            .select_from(offboarding_cases)
            .where(offboarding_cases.c.organization_id == organization_id)
        )
        if statuses:
            statement = statement.where(offboarding_cases.c.status.in_(tuple(statuses)))
        if employee_id is not None:
            statement = statement.where(offboarding_cases.c.employee_id == employee_id)
        return int(self._session.execute(statement).scalar_one())

    def next_case_no(self, *, organization_id: UUID, year: int) -> str:
        prefix = f"OFF-{year}-"
        rows: list[str] = list(
            self._session.execute(
                select(offboarding_cases.c.case_no).where(
                    offboarding_cases.c.organization_id == organization_id,
                    offboarding_cases.c.case_no.like(f"{prefix}%"),
                )
            ).scalars()
        )
        numbers: list[int] = []
        for value in rows:
            suffix = value.removeprefix(prefix)
            if suffix.isdigit():
                numbers.append(int(suffix))
        return f"{prefix}{max(numbers, default=0) + 1:03d}"

    def due_for_processing(self, *, on_date: date) -> tuple[OffboardingCase, ...]:
        """Cases whose last working day arrived and that need terminate/archive processing."""
        rows = self._session.execute(
            select(offboarding_cases)
            .where(
                offboarding_cases.c.status.in_(
                    (
                        OffboardingStatus.SETTLED.value,
                        OffboardingStatus.TERMINATED.value,
                    )
                ),
                offboarding_cases.c.last_working_day.is_not(None),
                offboarding_cases.c.last_working_day <= on_date,
            )
            .order_by(offboarding_cases.c.last_working_day, offboarding_cases.c.id)
        ).all()
        tasks = self._tasks([row.id for row in rows])
        return tuple(offboarding_case_to_domain(row, tasks.get(row.id, [])) for row in rows)

    def pending_request_count(self, employee_id: UUID) -> int:
        return int(
            self._session.execute(
                select(func.count())
                .select_from(requests)
                .where(
                    requests.c.subject_employee_id == employee_id,
                    requests.c.request_type != "resignation",
                    requests.c.status.in_(PENDING_REQUEST_STATUSES),
                )
            ).scalar_one()
        )

    def user_for_employee(self, employee_id: UUID) -> UUID | None:
        return self._session.execute(
            select(users.c.id)
            .join(employees, employees.c.person_id == users.c.person_id)
            .where(
                employees.c.id == employee_id,
                users.c.organization_id == employees.c.organization_id,
            )
            .limit(1)
        ).scalar_one_or_none()

    def annual_leave_buckets(self, employee_id: UUID) -> tuple[LeaveBucket, ...]:
        rows = self._session.execute(
            select(leave_balances)
            .join(absence_types, absence_types.c.id == leave_balances.c.absence_type_id)
            .where(
                leave_balances.c.employee_id == employee_id,
                absence_types.c.code == "annual",
            )
            .order_by(leave_balances.c.period_year)
        ).all()
        return tuple(
            LeaveBucket(
                period_year=int(row.period_year),
                entitlement_days=Decimal(row.entitlement_days),
                carried_over_days=Decimal(row.carried_over_days),
                used_days=Decimal(row.used_days),
                pending_days=Decimal(row.pending_days),
                adjustment_days=Decimal(row.adjustment_days),
            )
            for row in rows
        )

    def _tasks(self, case_ids: Sequence[UUID]) -> dict[UUID, list[Any]]:
        if not case_ids:
            return {}
        rows = self._session.execute(
            select(lifecycle_tasks)
            .where(lifecycle_tasks.c.offboarding_case_id.in_(tuple(case_ids)))
            .order_by(lifecycle_tasks.c.sequence, lifecycle_tasks.c.id)
        ).all()
        grouped: dict[UUID, list[Any]] = {case_id: [] for case_id in case_ids}
        for row in rows:
            grouped[row.offboarding_case_id].append(row)
        return grouped


class SqlNoticeRuleRepository:
    """Read-only notice rules; the seed owns writes."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def list_active(self, organization_id: UUID) -> tuple[NoticeRule, ...]:
        rows = self._session.execute(
            select(notice_rules)
            .where(
                notice_rules.c.organization_id == organization_id,
                notice_rules.c.is_active.is_(True),
            )
            .order_by(notice_rules.c.code)
        ).all()
        return tuple(notice_rule_to_domain(row) for row in rows)


class SqlCompensationRuleRepository:
    """Read-only compensation rules; the seed owns writes."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def get_unused_leave(self, organization_id: UUID, *, on_date: date) -> CompensationRule | None:
        row = self._session.execute(
            select(compensation_rules)
            .where(
                compensation_rules.c.organization_id == organization_id,
                compensation_rules.c.method == "unused_leave",
                compensation_rules.c.is_active.is_(True),
                compensation_rules.c.effective_from <= on_date,
                (
                    compensation_rules.c.effective_to.is_(None)
                    | (compensation_rules.c.effective_to > on_date)
                ),
            )
            .order_by(compensation_rules.c.effective_from.desc())
            .limit(1)
        ).one_or_none()
        return compensation_rule_to_domain(row) if row is not None else None


class SqlAgentTokenRepository:
    """Revoke scoped agent tokens on the last working day (AC-05)."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def revoke_for_user(
        self, user_id: UUID, *, now: datetime, revoked_by_user_id: UUID | None
    ) -> int:
        result = cast(
            "CursorResult[Any]",
            self._session.execute(
                update(agent_tokens)
                .where(
                    agent_tokens.c.user_id == user_id,
                    agent_tokens.c.status == "active",
                )
                .values(
                    status="revoked",
                    revoked_at=now,
                    revoked_by_user_id=revoked_by_user_id,
                    updated_at=now,
                    version=agent_tokens.c.version + 1,
                )
            ),
        )
        return int(result.rowcount or 0)

    def count_active_for_user(self, user_id: UUID) -> int:
        return int(
            self._session.execute(
                select(func.count())
                .select_from(agent_tokens)
                .where(agent_tokens.c.user_id == user_id, agent_tokens.c.status == "active")
            ).scalar_one()
        )
