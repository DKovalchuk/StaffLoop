"""CSV export route: accountant/director access and SHA header (AC-11, SPEC/16 §10)."""

from __future__ import annotations

from datetime import date, datetime
from pathlib import Path
from uuid import uuid4

import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from staffloop.bootstrap.app import create_app
from staffloop.bootstrap.seed import seed_all
from staffloop.bootstrap.seed.employment import employee_id
from staffloop.bootstrap.seed.personas import ORG_ID, user_id
from staffloop.bootstrap.settings import Settings
from staffloop.core.clock import BUSINESS_TIMEZONE, FixedClock
from staffloop.infrastructure.db.tables.absences import absence_types, absences
from staffloop.infrastructure.db.tables.documents import payroll_export_rows
from tests.integration.support import MigratedDb

pytestmark = pytest.mark.integration

NOW = datetime(2026, 3, 31, 10, 0, tzinfo=BUSINESS_TIMEZONE)
PERIOD = date(2026, 3, 1)
ROOT = Path(__file__).resolve().parents[2]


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
                employee_id=employee_id(1),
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
                employee_id=employee_id(1),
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


def test_director_downloads_both_exports(seeded: MigratedDb, tmp_path: Path) -> None:
    settings = Settings(
        _env_file=None,
        app_env="test",
        secret_key="test-secret-key",
        database_url=seeded.engine.url.render_as_string(hide_password=False),
        demo_mode=True,
        offline=True,
        documents_root=str(tmp_path),
        templates_root=str(ROOT),
    )
    app = create_app(settings)
    app.state.clock = FixedClock(NOW)
    with TestClient(app) as client:
        client.post("/api/v1/auth/login", json={"mode": "demo", "user_id": str(user_id(1))})
        borderou = client.get("/api/v1/exports/borderou?period=2026-03")
        pontaj = client.get("/api/v1/exports/pontaj?period=2026-03")
        other = TestClient(app).get("/api/v1/exports/borderou?period=2026-03")

    assert borderou.status_code == 200, borderou.text
    assert borderou.content.startswith(b"\xef\xbb\xbf")
    assert borderou.headers["x-export-sha256"]
    assert "borderou_2026-03.csv" in borderou.headers["content-disposition"]
    assert pontaj.status_code == 200
    assert len(pontaj.content.decode("utf-8-sig").split("\r\n")[0].split(";")) == 50
    assert other.status_code in {401, 403, 404}
