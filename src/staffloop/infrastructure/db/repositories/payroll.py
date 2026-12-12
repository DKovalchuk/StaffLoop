"""SQLAlchemy payroll export row repository."""

from __future__ import annotations

from collections.abc import Sequence
from uuid import UUID

from sqlalchemy import insert, select
from sqlalchemy.orm import Session

from staffloop.domain.documents_notifications.payroll import PayrollExportRow
from staffloop.infrastructure.db.mappers.payroll import payroll_to_domain, payroll_to_row
from staffloop.infrastructure.db.tables.documents import payroll_export_rows


class SqlPayrollRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def add_many(self, rows: Sequence[PayrollExportRow]) -> None:
        for row in rows:
            self._session.execute(insert(payroll_export_rows).values(**payroll_to_row(row)))
        self._session.flush()

    def list_for_employee(self, employee_id: UUID) -> tuple[PayrollExportRow, ...]:
        rows = self._session.execute(
            select(payroll_export_rows)
            .where(payroll_export_rows.c.employee_id == employee_id)
            .order_by(payroll_export_rows.c.period_month, payroll_export_rows.c.pay_code)
        ).all()
        return tuple(payroll_to_domain(row) for row in rows)
