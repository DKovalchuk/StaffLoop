"""Pontaj/borderou CSV contract (AC-11, SPEC/16 §10)."""

from __future__ import annotations

from datetime import date, datetime
from uuid import uuid4

import pytest
import sqlalchemy as sa
from sqlalchemy.orm import Session

from staffloop.application.documents.exports import BORDEROU_HEADER, BuildPayrollExport
from staffloop.bootstrap.seed import seed_all
from staffloop.bootstrap.seed.employment import employee_id
from staffloop.bootstrap.seed.personas import ORG_ID
from staffloop.core.clock import BUSINESS_TIMEZONE, FixedClock
from staffloop.domain.documents_notifications.payroll import ExportKind
from staffloop.infrastructure.availability.calendars import load_holiday_calendar
from staffloop.infrastructure.db.tables.absences import absence_types, absences
from staffloop.infrastructure.db.tables.documents import payroll_export_rows
from staffloop.infrastructure.db.uow import SqlUnitOfWorkFactory
from tests.integration.support import MigratedDb

pytestmark = pytest.mark.integration

NOW = datetime(2026, 3, 31, 10, 0, tzinfo=BUSINESS_TIMEZONE)
EMPLOYEE = employee_id(1)
PERIOD = date(2026, 3, 1)


@pytest.fixture
def seeded(migrated_db: MigratedDb) -> MigratedDb:
    seed_all(migrated_db.engine)
    absence_id = uuid4()
    with Session(migrated_db.engine) as session, session.begin():
        type_id = session.execute(
            sa.select(absence_types.c.id).where(absence_types.c.code == "annual")
        ).scalar_one()
        session.execute(
            sa.insert(absences).values(
                id=absence_id,
                organization_id=ORG_ID,
                employee_id=EMPLOYEE,
                absence_type_id=type_id,
                status="active",
                starts_on=date(2026, 3, 2),
                ends_on=date(2026, 3, 3),
                unit="calendar_days",
                days_count=2,
                working_days_count=2,
                hours_count=0,
                coverage_alert=False,
            )
        )
        session.execute(
            sa.insert(payroll_export_rows).values(
                id=uuid4(),
                organization_id=ORG_ID,
                employee_id=EMPLOYEE,
                absence_id=absence_id,
                export_kind="borderou",
                period_month=PERIOD,
                pay_code="ANN",
                absence_type_code="annual",
                days=2,
                generated_at=NOW,
            )
        )
    return migrated_db


def test_borderou_and_pontaj_stable_columns_and_encoding(seeded: MigratedDb) -> None:
    builder = BuildPayrollExport(
        SqlUnitOfWorkFactory(seeded.engine),  # type: ignore[arg-type]
        clock=FixedClock(NOW),
    )
    borderou = builder.execute(
        organization_id=ORG_ID,
        period_month=PERIOD,
        kind=ExportKind.BORDEROU,
        calendar=load_holiday_calendar(2026),
    )
    pontaj = builder.execute(
        organization_id=ORG_ID,
        period_month=PERIOD,
        kind=ExportKind.PONTAJ,
        calendar=load_holiday_calendar(2026),
    )

    borderou_text = borderou.content.decode("utf-8-sig")
    assert borderou_text.split("\r\n")[0] == ";".join(BORDEROU_HEADER)

    pontaj_text = pontaj.content.decode("utf-8-sig")
    header, row = pontaj_text.split("\r\n")[:2]
    assert len(header.split(";")) == 50
    cells = row.split(";")
    assert cells[8] == ""  # 1 March 2026 is a Sunday
    assert cells[9] == "ANN"
