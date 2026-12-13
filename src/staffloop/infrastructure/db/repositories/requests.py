"""SQLAlchemy repository for the Request aggregate and its approval steps."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from typing import Any, cast
from uuid import UUID

from sqlalchemy import insert, select, update
from sqlalchemy.engine import CursorResult
from sqlalchemy.orm import Session

from staffloop.domain.absences.request import Request
from staffloop.domain.shared.errors import ConcurrencyConflict
from staffloop.infrastructure.db.mappers.request import (
    approval_to_row,
    request_to_domain,
    request_to_row,
)
from staffloop.infrastructure.db.tables.requests import approvals, requests


class SqlRequestRepository:
    """Load and save a request with its approval steps in one transaction."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def get(self, request_id: UUID) -> Request | None:
        row = self._session.execute(
            select(requests).where(requests.c.id == request_id)
        ).one_or_none()
        if row is None:
            return None
        return request_to_domain(row, self._approvals(request_id))

    def add(self, request: Request) -> None:
        values = request_to_row(request)
        values["created_at"] = request.created_at
        self._session.execute(insert(requests).values(**values))
        for approval in request.approvals:
            approval_values = approval_to_row(approval)
            approval_values["created_at"] = approval.created_at
            self._session.execute(insert(approvals).values(**approval_values))
        self._session.flush()

    def save(self, request: Request, *, expected_version: int) -> None:
        values = request_to_row(request)
        values.pop("id", None)
        result = cast(
            "CursorResult[Any]",
            self._session.execute(
                update(requests)
                .where(
                    requests.c.id == request.id,
                    requests.c.version == expected_version,
                )
                .values(**values)
            ),
        )
        if result.rowcount == 0:
            raise ConcurrencyConflict(
                "request.version.stale",
                details={"request_id": str(request.id), "expected": expected_version},
            )
        for approval in request.approvals:
            exists = self._session.execute(
                select(approvals.c.id).where(approvals.c.id == approval.id)
            ).scalar_one_or_none()
            approval_values = approval_to_row(approval)
            if exists is None:
                approval_values["created_at"] = approval.created_at
                self._session.execute(insert(approvals).values(**approval_values))
            else:
                approval_values.pop("id", None)
                self._session.execute(
                    update(approvals).where(approvals.c.id == approval.id).values(**approval_values)
                )
        self._session.flush()

    def list_for_requester(
        self, user_id: UUID, *, statuses: Sequence[str] | None = None
    ) -> tuple[Request, ...]:
        statement = select(requests).where(requests.c.requested_by_user_id == user_id)
        if statuses:
            statement = statement.where(requests.c.status.in_(tuple(statuses)))
        rows = self._session.execute(statement.order_by(requests.c.created_at.desc())).all()
        return tuple(request_to_domain(row, self._approvals(row.id)) for row in rows)

    def list_for_approver(
        self, user_id: UUID, *, statuses: Sequence[str] | None = None
    ) -> tuple[Request, ...]:
        statement = select(requests).where(requests.c.current_approver_user_id == user_id)
        if statuses:
            statement = statement.where(requests.c.status.in_(tuple(statuses)))
        rows = self._session.execute(statement.order_by(requests.c.created_at.desc())).all()
        return tuple(request_to_domain(row, self._approvals(row.id)) for row in rows)

    def list_for_subject(
        self, employee_id: UUID, *, statuses: Sequence[str] | None = None
    ) -> tuple[Request, ...]:
        statement = select(requests).where(requests.c.subject_employee_id == employee_id)
        if statuses:
            statement = statement.where(requests.c.status.in_(tuple(statuses)))
        rows = self._session.execute(statement.order_by(requests.c.created_at.desc())).all()
        return tuple(request_to_domain(row, self._approvals(row.id)) for row in rows)

    def list_for_veto(
        self,
        organization_id: UUID,
        *,
        org_unit_ids: Sequence[UUID],
        now: datetime,
    ) -> tuple[Request, ...]:
        if not org_unit_ids:
            return ()
        rows = self._session.execute(
            select(requests)
            .where(
                requests.c.organization_id == organization_id,
                requests.c.status.in_(("auto_approved", "approved", "materialized")),
                requests.c.org_unit_id.in_(tuple(org_unit_ids)),
                requests.c.veto_until.is_not(None),
                requests.c.veto_until >= now,
            )
            .order_by(requests.c.created_at.desc())
        ).all()
        return tuple(request_to_domain(row, self._approvals(row.id)) for row in rows)

    def _approvals(self, request_id: UUID) -> list[Any]:
        return list(
            self._session.execute(
                select(approvals)
                .where(approvals.c.request_id == request_id)
                .order_by(approvals.c.step_no)
            ).all()
        )
