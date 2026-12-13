"""Read model for the dossier manifest (SPEC/16 §9.1)."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any
from uuid import UUID

import sqlalchemy as sa
from sqlalchemy.orm import Session

from staffloop.infrastructure.db.tables.absences import absences
from staffloop.infrastructure.db.tables.identity_access import organizations, people
from staffloop.infrastructure.db.tables.people import employees


class SqlDossierReadModel:
    def __init__(self, session: Session) -> None:
        self._session = session

    def employee(self, employee_id: UUID) -> Mapping[str, Any] | None:
        row = self._session.execute(
            sa.select(
                employees.c.employee_no,
                employees.c.hire_date,
                employees.c.status,
                employees.c.termination_date,
                people.c.first_name,
                people.c.last_name,
                people.c.middle_name,
                people.c.national_id,
                organizations.c.legal_name,
                organizations.c.idno,
            )
            .join(people, people.c.id == employees.c.person_id)
            .join(organizations, organizations.c.id == employees.c.organization_id)
            .where(employees.c.id == employee_id)
        ).one_or_none()
        if row is None:
            return None
        full_name = " ".join(
            part for part in (row.last_name, row.first_name, row.middle_name) if part
        )
        absences_count = self._session.execute(
            sa.select(sa.func.count())
            .select_from(absences)
            .where(absences.c.employee_id == employee_id, absences.c.status == "active")
        ).scalar_one()
        return {
            "employee_no": row.employee_no,
            "full_name": full_name,
            "idnp": row.national_id or "",
            "hire_date": row.hire_date,
            "status": row.status,
            "termination_date": row.termination_date,
            "org_legal_name": row.legal_name,
            "org_idno": row.idno,
            "absences_count": int(absences_count),
        }
