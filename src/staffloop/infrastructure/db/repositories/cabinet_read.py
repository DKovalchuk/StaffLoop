"""SQL read model for the employee cabinet (T07 P02)."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import text
from sqlalchemy.orm import Session

from staffloop.application.absences.cabinet import CabinetBalance, CabinetIdentity


class SqlCabinetReadModel:
    """One query for the identity strip; balances come from the request read model."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def identity(self, user_id: UUID) -> CabinetIdentity | None:
        row = self._session.execute(
            text(
                """
                SELECT u.id AS user_id,
                       p.first_name, p.last_name, p.email AS person_email,
                       COALESCE(ai.email_at_provider, p.email) AS login_email,
                       e.id AS employee_id, e.employee_no, e.hire_date,
                       e.probation_end_date, e.status AS employee_status,
                       ou.name AS org_unit_name,
                       pos.title AS position_title,
                       c.contract_type, c.term_type,
                       mp.first_name AS manager_first, mp.last_name AS manager_last
                FROM users u
                JOIN people p ON p.id = u.person_id
                LEFT JOIN auth_identities ai
                    ON ai.user_id = u.id AND ai.provider = 'local'
                LEFT JOIN LATERAL (
                    SELECT e2.id
                    FROM employees e2
                    WHERE e2.person_id = p.id
                      AND e2.organization_id = u.organization_id
                      AND e2.status <> 'alumni'
                    ORDER BY e2.hire_date DESC
                    LIMIT 1
                ) e0 ON true
                LEFT JOIN employees e ON e.id = e0.id
                LEFT JOIN org_units ou ON ou.id = e.org_unit_id
                LEFT JOIN positions pos ON pos.id = e.position_id
                LEFT JOIN LATERAL (
                    SELECT contract_type, term_type
                    FROM employment_contracts
                    WHERE employee_id = e.id AND is_current
                    ORDER BY start_date DESC
                    LIMIT 1
                ) c ON true
                LEFT JOIN employees me ON me.id = e.manager_employee_id
                LEFT JOIN people mp ON mp.id = me.person_id
                WHERE u.id = :user_id
                LIMIT 1
                """
            ),
            {"user_id": user_id},
        ).one_or_none()
        if row is None:
            return None
        name = " ".join(part for part in (row.first_name, row.last_name) if part).strip()
        manager = " ".join(part for part in (row.manager_first, row.manager_last) if part).strip()
        return CabinetIdentity(
            employee_id=row.employee_id,
            display_name=name or row.login_email or "",
            email=row.login_email or row.person_email or "",
            position=row.position_title,
            org_unit=row.org_unit_name,
            manager_name=manager or None,
            contract_type=row.contract_type,
            term_type=row.term_type,
            hire_date=row.hire_date,
            probation_end_date=row.probation_end_date,
            employee_no=row.employee_no,
            has_employee_record=row.employee_id is not None,
        )

    def balances(self, employee_id: UUID, year: int) -> tuple[CabinetBalance, ...]:
        rows = self._session.execute(
            text(
                """
                SELECT t.code, b.unit, b.period_year,
                       b.entitlement_days + b.carried_over_days + b.adjustment_days AS entitlement,
                       b.used_days, b.pending_days,
                       b.entitlement_days + b.carried_over_days + b.adjustment_days
                           - b.used_days - b.pending_days AS available
                FROM leave_balances b
                JOIN absence_types t ON t.id = b.absence_type_id
                WHERE b.employee_id = :employee_id
                  AND b.period_year = :year
                  AND t.code IN (
                    'annual', 'sick', 'unpaid', 'maternity', 'parental_paid', 'parental_unpaid'
                  )
                ORDER BY CASE t.code
                    WHEN 'annual' THEN 1
                    WHEN 'sick' THEN 2
                    WHEN 'unpaid' THEN 3
                    WHEN 'maternity' THEN 4
                    WHEN 'parental_paid' THEN 5
                    ELSE 6
                END
                """
            ),
            {"employee_id": employee_id, "year": year},
        ).all()
        return tuple(
            CabinetBalance(
                code=row.code,
                unit=row.unit,
                period_year=row.period_year,
                entitlement=row.entitlement,
                used=row.used_days,
                pending=row.pending_days,
                available=row.available,
            )
            for row in rows
        )
