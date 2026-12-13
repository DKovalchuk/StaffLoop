"""SQLAlchemy repositories for absence types, leave balances and absences."""

from __future__ import annotations

from typing import Any, cast
from uuid import UUID

from sqlalchemy import insert, select, update
from sqlalchemy.engine import CursorResult
from sqlalchemy.orm import Session

from staffloop.domain.absences.absence import Absence
from staffloop.domain.absences.absence_type import AbsenceType
from staffloop.domain.absences.balance import LeaveBalance
from staffloop.domain.shared.errors import ConcurrencyConflict
from staffloop.infrastructure.db.mappers.absence import (
    absence_to_domain,
    absence_to_row,
    absence_type_to_domain,
    balance_to_domain,
    balance_to_row,
)
from staffloop.infrastructure.db.tables.absences import absence_types, absences, leave_balances


class SqlAbsenceTypeRepository:
    """Read-only configuration repository; the seed/admin path owns writes."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def get_by_code(self, organization_id: UUID, code: str) -> AbsenceType | None:
        row = self._session.execute(
            select(absence_types).where(
                absence_types.c.organization_id == organization_id,
                absence_types.c.code == code,
            )
        ).one_or_none()
        return absence_type_to_domain(row) if row is not None else None

    def list_for_organization(self, organization_id: UUID) -> list[AbsenceType]:
        rows = self._session.execute(
            select(absence_types)
            .where(absence_types.c.organization_id == organization_id)
            .order_by(absence_types.c.code)
        ).all()
        return [absence_type_to_domain(row) for row in rows]


class SqlLeaveBalanceRepository:
    """Load and save LeaveBalance with optimistic locking."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def get(self, balance_id: UUID) -> LeaveBalance | None:
        row = self._session.execute(
            select(leave_balances).where(leave_balances.c.id == balance_id)
        ).one_or_none()
        return balance_to_domain(row) if row is not None else None

    def list_for_employee(self, employee_id: UUID) -> list[LeaveBalance]:
        rows = self._session.execute(
            select(leave_balances)
            .where(leave_balances.c.employee_id == employee_id)
            .order_by(leave_balances.c.period_year)
        ).all()
        return [balance_to_domain(row) for row in rows]

    def add(self, balance: LeaveBalance) -> None:
        self._session.execute(insert(leave_balances).values(**balance_to_row(balance)))
        self._session.flush()

    def save(self, balance: LeaveBalance, *, expected_version: int) -> None:
        values = balance_to_row(balance)
        mutable = {
            key: values[key]
            for key in (
                "entitlement_days",
                "carried_over_days",
                "used_days",
                "pending_days",
                "adjustment_days",
                "expires_at",
                "version",
            )
        }
        result = cast(
            "CursorResult[Any]",
            self._session.execute(
                update(leave_balances)
                .where(
                    leave_balances.c.id == balance.id,
                    leave_balances.c.version == expected_version,
                )
                .values(**mutable)
            ),
        )
        if result.rowcount == 0:
            raise ConcurrencyConflict(
                "leave_balance.version.stale",
                details={"balance_id": str(balance.id), "expected": expected_version},
            )
        self._session.flush()


class SqlAbsenceRepository:
    """Load and save Absence with optimistic locking."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def get(self, absence_id: UUID) -> Absence | None:
        row = self._session.execute(
            select(absences).where(absences.c.id == absence_id)
        ).one_or_none()
        return absence_to_domain(row) if row is not None else None

    def get_by_request(self, request_id: UUID) -> Absence | None:
        row = self._session.execute(
            select(absences)
            .where(absences.c.request_id == request_id)
            .order_by(absences.c.created_at.desc())
            .limit(1)
        ).one_or_none()
        return absence_to_domain(row) if row is not None else None

    def add(self, absence: Absence) -> None:
        self._session.execute(insert(absences).values(**absence_to_row(absence)))
        self._session.flush()

    def save(self, absence: Absence, *, expected_version: int) -> None:
        values = absence_to_row(absence)
        mutable = {
            key: values[key] for key in ("status", "document_id", "coverage_alert", "version")
        }
        result = cast(
            "CursorResult[Any]",
            self._session.execute(
                update(absences)
                .where(absences.c.id == absence.id, absences.c.version == expected_version)
                .values(**mutable)
            ),
        )
        if result.rowcount == 0:
            raise ConcurrencyConflict(
                "absence.version.stale",
                details={"absence_id": str(absence.id), "expected": expected_version},
            )
        self._session.flush()
