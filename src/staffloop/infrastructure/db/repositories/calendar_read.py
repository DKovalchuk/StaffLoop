"""SQL team-calendar read model (T07 P06)."""

from __future__ import annotations

from datetime import date
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.orm import Session

from staffloop.application.absences.cabinet_ports import TeamAbsence


class SqlCalendarReadModel:
    """Team absences and coverage configuration for the manager's subtree."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def team_absences(
        self, *, org_unit_ids: tuple[UUID, ...], starts_on: date, ends_on: date
    ) -> tuple[TeamAbsence, ...]:
        if not org_unit_ids:
            return ()
        rows = self._session.execute(
            text(
                """
                SELECT a.employee_id, p.first_name, p.last_name,
                       t.code AS absence_type, a.status, a.starts_on, a.ends_on
                FROM absences a
                JOIN employees e ON e.id = a.employee_id
                JOIN people p ON p.id = e.person_id
                JOIN absence_types t ON t.id = a.absence_type_id
                WHERE e.org_unit_id = ANY(:unit_ids)
                  AND e.status <> 'alumni'
                  AND a.status IN ('planned', 'active', 'completed')
                  AND a.starts_on <= :ends_on AND a.ends_on >= :starts_on
                ORDER BY a.starts_on, p.last_name, p.first_name
                """
            ),
            {
                "unit_ids": list(org_unit_ids),
                "starts_on": starts_on,
                "ends_on": ends_on,
            },
        ).all()
        return tuple(
            TeamAbsence(
                employee_id=row.employee_id,
                employee_name=f"{row.first_name} {row.last_name}".strip(),
                absence_type=row.absence_type,
                status=row.status,
                starts_on=row.starts_on,
                ends_on=row.ends_on,
            )
            for row in rows
        )

    def coverage_threshold(self, org_unit_ids: tuple[UUID, ...]) -> int:
        if not org_unit_ids:
            return 0
        total: int = self._session.execute(
            text(
                """
                SELECT COALESCE(SUM(minimum_staff), 0)
                FROM coverage_requirements
                WHERE org_unit_id = ANY(:unit_ids) AND is_active
                """
            ),
            {"unit_ids": list(org_unit_ids)},
        ).scalar_one()
        return int(total or 0)

    def team_size(self, org_unit_ids: tuple[UUID, ...]) -> int:
        if not org_unit_ids:
            return 0
        total: int = self._session.execute(
            text(
                """
                SELECT COUNT(*) FROM employees
                WHERE org_unit_id = ANY(:unit_ids) AND status IN ('active', 'on_leave', 'leaving')
                """
            ),
            {"unit_ids": list(org_unit_ids)},
        ).scalar_one()
        return int(total or 0)
