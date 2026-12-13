from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import date
from typing import Any
from uuid import UUID

import sqlalchemy as sa
from sqlalchemy.orm import Session

from staffloop.infrastructure.db.tables.absences import absences
from staffloop.infrastructure.db.tables.documents import documents, payroll_export_rows
from staffloop.infrastructure.db.tables.identity_access import org_units, people
from staffloop.infrastructure.db.tables.people import (
    employees,
    employment_contracts,
    positions,
    work_schedules,
)
from staffloop.infrastructure.db.tables.requests import requests


class SqlPayrollExportReadModel:
    def __init__(self, session: Session) -> None:
        self._session = session

    def rows(
        self,
        *,
        organization_id: UUID,
        period_month: date,
        org_unit_id: UUID | None = None,
    ) -> Sequence[Mapping[str, Any]]:
        query = (
            sa.select(
                payroll_export_rows.c.employee_id,
                payroll_export_rows.c.absence_id,
                payroll_export_rows.c.period_month,
                payroll_export_rows.c.pay_code,
                payroll_export_rows.c.absence_type_code,
                payroll_export_rows.c.days,
                payroll_export_rows.c.description,
                employees.c.employee_no,
                employees.c.org_unit_id,
                people.c.first_name,
                people.c.last_name,
                org_units.c.name.label("org_unit"),
                positions.c.title.label("position"),
                employment_contracts.c.term_type,
                employment_contracts.c.fte,
                work_schedules.c.kind.label("schedule_kind"),
                absences.c.starts_on,
                absences.c.ends_on,
                absences.c.unit,
                requests.c.request_no,
                documents.c.doc_number.label("order_doc_number"),
            )
            .select_from(payroll_export_rows)
            .join(employees, employees.c.id == payroll_export_rows.c.employee_id)
            .join(people, people.c.id == employees.c.person_id)
            .join(org_units, org_units.c.id == employees.c.org_unit_id)
            .outerjoin(positions, positions.c.id == employees.c.position_id)
            .outerjoin(
                employment_contracts,
                employment_contracts.c.employee_id == employees.c.id,
            )
            .outerjoin(work_schedules, work_schedules.c.id == employees.c.schedule_id)
            .outerjoin(absences, absences.c.id == payroll_export_rows.c.absence_id)
            .outerjoin(requests, requests.c.id == absences.c.request_id)
            .outerjoin(documents, documents.c.id == absences.c.document_id)
            .where(
                payroll_export_rows.c.organization_id == organization_id,
                payroll_export_rows.c.period_month == period_month,
            )
            .where(employees.c.org_unit_id == org_unit_id if org_unit_id is not None else sa.true())
            .order_by(
                employees.c.employee_no,
                payroll_export_rows.c.pay_code,
                absences.c.starts_on,
            )
        )
        return tuple(dict(row) for row in self._session.execute(query).mappings())
