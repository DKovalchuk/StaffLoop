"""Absence type, leave balance and absence persistence against PostgreSQL."""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from sqlalchemy import insert, text
from sqlalchemy.orm import Session

from staffloop.domain.absences.absence import Absence
from staffloop.domain.absences.absence_type import ABSENCE_TYPES, AbsenceCode, AbsenceUnit
from staffloop.domain.absences.balance import LeaveBalance
from staffloop.domain.shared.errors import ConcurrencyConflict
from staffloop.infrastructure.db.mappers.absence import absence_type_to_row
from staffloop.infrastructure.db.repositories.absence import (
    SqlAbsenceRepository,
    SqlAbsenceTypeRepository,
    SqlLeaveBalanceRepository,
)
from staffloop.infrastructure.db.tables.absences import absence_types
from tests.integration.support import MigratedDb

pytestmark = pytest.mark.integration

NOW = datetime(2026, 6, 15, 9, 0, tzinfo=UTC)
ORG = UUID("13000000-0000-4000-8000-000000000001")
PERSON = UUID("13000000-0000-4000-8000-000000000002")
UNIT = UUID("13000000-0000-4000-8000-000000000003")
SCHEDULE = UUID("13000000-0000-4000-8000-000000000004")
EMPLOYEE = UUID("13000000-0000-4000-8000-000000000005")
TYPE = UUID("13000000-0000-4000-8000-000000000006")


def seed_employee(engine: object) -> None:
    with engine.begin() as connection:  # type: ignore[attr-defined]
        connection.execute(
            text(
                "INSERT INTO organizations (id, code, name, legal_name, country_code) "
                "VALUES (:id, 'ORG-ABS', 'StaffLoop', 'StaffLoop SRL', 'MD')"
            ),
            {"id": ORG},
        )
        connection.execute(
            text(
                "INSERT INTO people (id, organization_id, first_name, last_name, locale) "
                "VALUES (:id, :org, 'Test', 'Employee', 'ru')"
            ),
            {"id": PERSON, "org": ORG},
        )
        connection.execute(
            text(
                "INSERT INTO org_units "
                "(id, organization_id, code, name, unit_type, path) "
                "VALUES (:id, :org, 'UNIT', 'Unit', 'department', :path)"
            ),
            {"id": UNIT, "org": ORG, "path": f"/{UNIT}/"},
        )
        connection.execute(
            text(
                "INSERT INTO work_schedules "
                "(id, organization_id, code, name, kind, weekly_hours, effective_from) "
                "VALUES (:id, :org, 'W40', '40 hours', 'weekly', 40, :from_date)"
            ),
            {"id": SCHEDULE, "org": ORG, "from_date": date(2026, 1, 1)},
        )
        connection.execute(
            text(
                "INSERT INTO employees "
                "(id, organization_id, person_id, employee_no, org_unit_id, status, hire_date, "
                "fte, schedule_id) "
                "VALUES (:id, :org, :person, 'E-ABS', :unit, 'active', :hire, 1.0, :schedule)"
            ),
            {
                "id": EMPLOYEE,
                "org": ORG,
                "person": PERSON,
                "unit": UNIT,
                "hire": date(2020, 1, 1),
                "schedule": SCHEDULE,
            },
        )


def seed_absence_type(engine: object) -> None:
    row = absence_type_to_row(ABSENCE_TYPES[AbsenceCode.ANNUAL])
    row.update({"id": TYPE, "organization_id": ORG, "version": 0})
    with engine.begin() as connection:  # type: ignore[attr-defined]
        connection.execute(insert(absence_types).values(**row))


def make_balance() -> LeaveBalance:
    return LeaveBalance.grant(
        balance_id=uuid4(),
        organization_id=ORG,
        employee_id=EMPLOYEE,
        absence_type_id=TYPE,
        period_year=2026,
        unit=AbsenceUnit.CALENDAR_DAYS,
        entitlement_days=Decimal("28"),
    )


def make_absence() -> Absence:
    return Absence.plan(
        absence_id=uuid4(),
        organization_id=ORG,
        employee_id=EMPLOYEE,
        absence_type_id=TYPE,
        starts_on=date(2026, 7, 20),
        ends_on=date(2026, 7, 24),
        unit=AbsenceUnit.CALENDAR_DAYS,
        days_count=Decimal("5"),
        now=NOW,
    )


def test_absence_type_round_trip_and_list(migrated_db: MigratedDb) -> None:
    seed_employee(migrated_db.engine)
    seed_absence_type(migrated_db.engine)

    with Session(migrated_db.engine) as session:
        repository = SqlAbsenceTypeRepository(session)
        loaded = repository.get_by_code(ORG, "annual")
        listed = repository.list_for_organization(ORG)
        missing = repository.get_by_code(ORG, "missing")

    assert loaded is not None
    assert loaded.code is AbsenceCode.ANNUAL
    assert loaded.min_split_part_days == Decimal("14")
    assert loaded.variants["first_year_after_months"] == 6
    assert [item.code for item in listed] == [AbsenceCode.ANNUAL]
    assert missing is None


def test_leave_balance_round_trip_and_lock(migrated_db: MigratedDb) -> None:
    seed_employee(migrated_db.engine)
    seed_absence_type(migrated_db.engine)
    balance = make_balance()

    with Session(migrated_db.engine) as session, session.begin():
        SqlLeaveBalanceRepository(session).add(balance)

    with Session(migrated_db.engine) as session:
        loaded = SqlLeaveBalanceRepository(session).get(balance.id)
    assert loaded is not None
    assert loaded.available_days == Decimal("28")

    loaded.reserve(Decimal("5"))
    with Session(migrated_db.engine) as session, session.begin():
        SqlLeaveBalanceRepository(session).save(loaded, expected_version=0)

    with Session(migrated_db.engine) as session:
        reloaded = SqlLeaveBalanceRepository(session).get(balance.id)
        assert reloaded is not None
        assert reloaded.pending_days == Decimal("5")
        assert reloaded.version == 1
        with pytest.raises(ConcurrencyConflict):
            SqlLeaveBalanceRepository(session).save(reloaded, expected_version=0)


def test_absence_round_trip_activate_and_complete(migrated_db: MigratedDb) -> None:
    seed_employee(migrated_db.engine)
    seed_absence_type(migrated_db.engine)
    absence = make_absence()

    with Session(migrated_db.engine) as session, session.begin():
        SqlAbsenceRepository(session).add(absence)

    with Session(migrated_db.engine) as session:
        loaded = SqlAbsenceRepository(session).get(absence.id)
    assert loaded is not None
    assert loaded.version == 1

    loaded.activate(now=NOW, today=date(2026, 7, 20))
    with Session(migrated_db.engine) as session, session.begin():
        SqlAbsenceRepository(session).save(loaded, expected_version=1)

    loaded.complete(now=NOW, today=date(2026, 7, 25))
    with Session(migrated_db.engine) as session, session.begin():
        SqlAbsenceRepository(session).save(loaded, expected_version=2)

    with Session(migrated_db.engine) as session:
        reloaded = SqlAbsenceRepository(session).get(absence.id)
        assert reloaded is not None
        assert reloaded.status.value == "completed"
        assert reloaded.version == 3
        assert SqlAbsenceRepository(session).get(uuid4()) is None
        with pytest.raises(ConcurrencyConflict):
            SqlAbsenceRepository(session).save(reloaded, expected_version=1)
