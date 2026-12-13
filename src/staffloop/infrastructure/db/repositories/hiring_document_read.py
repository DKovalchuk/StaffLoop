"""Read model for offer/CIM document contexts (SPEC/16 §4)."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any
from uuid import UUID

import sqlalchemy as sa
from sqlalchemy.orm import Session

from staffloop.infrastructure.db.tables.hiring import candidates, offers, requisitions
from staffloop.infrastructure.db.tables.identity_access import (
    org_units,
    organizations,
    people,
)
from staffloop.infrastructure.db.tables.people import (
    employees,
    employment_contracts,
    positions,
    work_schedules,
)


class SqlHiringDocumentReadModel:
    def __init__(self, session: Session) -> None:
        self._session = session

    def offer(self, offer_id: UUID) -> Mapping[str, Any] | None:
        managers = people.alias("managers")
        row = (
            self._session.execute(
                sa.select(
                    offers.c.offer_no,
                    offers.c.term_type,
                    offers.c.start_date,
                    offers.c.end_date,
                    offers.c.probation_end_date,
                    offers.c.expires_at,
                    offers.c.salary_amount,
                    offers.c.currency,
                    offers.c.acceptance_token_hash,
                    candidates.c.first_name,
                    candidates.c.last_name,
                    candidates.c.email,
                    positions.c.title.label("position"),
                    org_units.c.name.label("org_unit"),
                    organizations.c.legal_name,
                    organizations.c.idno,
                    work_schedules.c.name.label("schedule_name"),
                    work_schedules.c.kind.label("schedule_kind"),
                    work_schedules.c.weekly_hours,
                    managers.c.first_name.label("manager_first"),
                    managers.c.last_name.label("manager_last"),
                )
                .select_from(offers)
                .join(candidates, candidates.c.id == offers.c.candidate_id)
                .join(requisitions, requisitions.c.id == offers.c.requisition_id)
                .outerjoin(positions, positions.c.id == offers.c.position_id)
                .join(org_units, org_units.c.id == offers.c.org_unit_id)
                .join(organizations, organizations.c.id == offers.c.organization_id)
                .outerjoin(work_schedules, work_schedules.c.id == offers.c.work_schedule_id)
                .outerjoin(
                    employees,
                    employees.c.id == requisitions.c.hiring_manager_employee_id,
                )
                .outerjoin(managers, managers.c.id == employees.c.person_id)
                .where(offers.c.id == offer_id)
            )
            .mappings()
            .one_or_none()
        )
        return dict(row) if row is not None else None

    def cim(self, employee_id: UUID) -> Mapping[str, Any] | None:
        row = (
            self._session.execute(
                sa.select(
                    employees.c.employee_no,
                    employees.c.hire_date,
                    people.c.first_name,
                    people.c.last_name,
                    people.c.middle_name,
                    people.c.national_id,
                    people.c.birth_date,
                    people.c.address,
                    employment_contracts.c.contract_no,
                    employment_contracts.c.term_type,
                    employment_contracts.c.start_date,
                    employment_contracts.c.end_date,
                    employment_contracts.c.probation_months,
                    employment_contracts.c.weekly_hours,
                    employment_contracts.c.fte,
                    employment_contracts.c.gross_salary,
                    employment_contracts.c.currency,
                    positions.c.title.label("position"),
                    org_units.c.name.label("org_unit"),
                    organizations.c.legal_name,
                    organizations.c.idno,
                    work_schedules.c.kind.label("schedule_kind"),
                    work_schedules.c.weekly_hours.label("schedule_weekly_hours"),
                )
                .select_from(employees)
                .join(people, people.c.id == employees.c.person_id)
                .join(org_units, org_units.c.id == employees.c.org_unit_id)
                .join(organizations, organizations.c.id == employees.c.organization_id)
                .outerjoin(positions, positions.c.id == employees.c.position_id)
                .outerjoin(
                    employment_contracts,
                    sa.and_(
                        employment_contracts.c.employee_id == employees.c.id,
                        employment_contracts.c.is_current.is_(True),
                    ),
                )
                .outerjoin(work_schedules, work_schedules.c.id == employees.c.schedule_id)
                .where(employees.c.id == employee_id)
            )
            .mappings()
            .one_or_none()
        )
        return dict(row) if row is not None else None
