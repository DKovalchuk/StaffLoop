"""Absence type, leave balance and absence persistence against PostgreSQL."""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from sqlalchemy import insert, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from staffloop.domain.absences.absence import Absence
from staffloop.domain.absences.absence_type import ABSENCE_TYPES, AbsenceCode, AbsenceUnit
from staffloop.domain.absences.balance import LeaveBalance
from staffloop.domain.shared.errors import ConcurrencyConflict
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


def absence_type_row(
    code: AbsenceCode, type_id: UUID, *, verify: bool = False
) -> dict[str, object]:
    item = ABSENCE_TYPES[code]
    return {
        "id": type_id,
        "organization_id": ORG,
        "code": item.code.value,
        "unit": item.unit.value,
        "requires_approval": item.requires_approval,
        "requires_documents": item.requires_documents,
        "document_kind": item.document_kind,
        "document_gate": item.document_gate,
        "coverage_alert": item.coverage_alert,
        "paid": item.paid,
        "statutory": item.statutory,
        "policy_only": item.policy_only,
        "max_days_per_year": item.max_days_per_year,
        "max_days_per_request": item.max_days_per_request,
        "min_split_part_days": item.min_split_part_days,
        "payment_config": dict(item.payment_config) or None,
        "variants": dict(item.variants),
        "legal_basis": item.legal_basis,
        "source_ref": item.source_ref,
        "verify": verify,
        "pending_reform": item.pending_reform,
        "is_active": item.is_active,
        "version": 0,
    }


def seed_absence_type(engine: object) -> None:
    with engine.begin() as connection:  # type: ignore[attr-defined]
        connection.execute(
            insert(absence_types).values(**absence_type_row(AbsenceCode.ANNUAL, TYPE))
        )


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
    sick_id = uuid4()
    with migrated_db.engine.begin() as connection:
        connection.execute(
            insert(absence_types).values(**absence_type_row(AbsenceCode.SICK, sick_id, verify=True))
        )

    with Session(migrated_db.engine) as session:
        repository = SqlAbsenceTypeRepository(session)
        loaded = repository.get_by_code(ORG, "annual")
        sick = repository.get_by_code(ORG, "sick")
        listed = repository.list_for_organization(ORG)
        missing = repository.get_by_code(ORG, "missing")

    assert loaded is not None
    assert loaded.code is AbsenceCode.ANNUAL
    assert loaded.min_split_part_days == Decimal("14")
    assert loaded.variants["first_year_after_months"] == 6
    assert [item.code for item in listed] == [AbsenceCode.ANNUAL, AbsenceCode.SICK]
    assert missing is None
    assert sick is not None
    assert sick.verify is True
    assert sick.document_kind == "medical_certificate"
    assert sick.payment_config["employer_first_calendar_days_per_episode"] == 5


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


def test_balance_round_trip_all_fields(migrated_db: MigratedDb) -> None:
    seed_employee(migrated_db.engine)
    seed_absence_type(migrated_db.engine)
    balance = LeaveBalance.grant(
        balance_id=uuid4(),
        organization_id=ORG,
        employee_id=EMPLOYEE,
        absence_type_id=TYPE,
        period_year=2026,
        unit=AbsenceUnit.CALENDAR_DAYS,
        entitlement_days=Decimal("28"),
        carried_over_days=Decimal("3"),
        used_days=Decimal("2"),
        pending_days=Decimal("1"),
        adjustment_days=Decimal("0.5"),
        expires_at=date(2027, 3, 31),
    )
    with Session(migrated_db.engine) as session, session.begin():
        SqlLeaveBalanceRepository(session).add(balance)

    with Session(migrated_db.engine) as session:
        loaded = SqlLeaveBalanceRepository(session).get(balance.id)
    assert loaded is not None
    assert loaded.carried_over_days == Decimal("3")
    assert loaded.used_days == Decimal("2")
    assert loaded.pending_days == Decimal("1")
    assert loaded.adjustment_days == Decimal("0.5")
    assert loaded.expires_at == date(2027, 3, 31)


def test_duplicate_balance_is_rejected_and_rolled_back(migrated_db: MigratedDb) -> None:
    seed_employee(migrated_db.engine)
    seed_absence_type(migrated_db.engine)
    first = make_balance()
    second = make_balance()
    with Session(migrated_db.engine) as session, session.begin():
        SqlLeaveBalanceRepository(session).add(first)

    with pytest.raises(IntegrityError), Session(migrated_db.engine) as session, session.begin():
        SqlLeaveBalanceRepository(session).add(second)

    with migrated_db.engine.connect() as connection:
        rows = connection.execute(text("SELECT count(*) FROM leave_balances")).scalar_one()
    assert rows == 1


def test_absence_with_unknown_type_rolls_back(migrated_db: MigratedDb) -> None:
    seed_employee(migrated_db.engine)
    absence = make_absence()
    absence.absence_type_id = uuid4()
    with pytest.raises(IntegrityError), Session(migrated_db.engine) as session, session.begin():
        SqlAbsenceRepository(session).add(absence)

    with migrated_db.engine.connect() as connection:
        rows = connection.execute(text("SELECT count(*) FROM absences")).scalar_one()
    assert rows == 0


def test_conflict_codes_are_typed(migrated_db: MigratedDb) -> None:
    seed_employee(migrated_db.engine)
    seed_absence_type(migrated_db.engine)
    balance = make_balance()
    with Session(migrated_db.engine) as session, session.begin():
        SqlLeaveBalanceRepository(session).add(balance)

    with Session(migrated_db.engine) as session:
        loaded = SqlLeaveBalanceRepository(session).get(balance.id)
    assert loaded is not None
    loaded.reserve(Decimal("1"))
    with Session(migrated_db.engine) as session, session.begin():
        SqlLeaveBalanceRepository(session).save(loaded, expected_version=0)

    with Session(migrated_db.engine) as session:
        stale = SqlLeaveBalanceRepository(session).get(balance.id)
    assert stale is not None
    try:
        with Session(migrated_db.engine) as session, session.begin():
            SqlLeaveBalanceRepository(session).save(stale, expected_version=0)
    except ConcurrencyConflict as error:
        assert error.code == "leave_balance.version.stale"
    else:
        raise AssertionError("expected ConcurrencyConflict")


def test_absence_round_trip_optional_fields(migrated_db: MigratedDb) -> None:
    seed_employee(migrated_db.engine)
    seed_absence_type(migrated_db.engine)
    absence = Absence.plan(
        absence_id=uuid4(),
        organization_id=ORG,
        employee_id=EMPLOYEE,
        absence_type_id=TYPE,
        starts_on=date(2026, 7, 20),
        ends_on=date(2026, 7, 24),
        unit=AbsenceUnit.WORKING_DAYS,
        days_count=Decimal("5"),
        working_days_count=Decimal("5"),
        hours_count=Decimal("0"),
        coverage_alert=True,
        now=NOW,
    )
    with Session(migrated_db.engine) as session, session.begin():
        SqlAbsenceRepository(session).add(absence)

    with Session(migrated_db.engine) as session:
        loaded = SqlAbsenceRepository(session).get(absence.id)
    assert loaded is not None
    assert loaded.request_id is None
    assert loaded.document_id is None
    assert loaded.coverage_alert is True
    assert loaded.working_days_count == Decimal("5")
