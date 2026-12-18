"""Version endpoint contract against a migrated PostgreSQL schema."""

from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from staffloop.bootstrap.app import create_app
from staffloop.bootstrap.settings import Settings
from staffloop.bootstrap.version import API_VERSION, SPEC_VERSION
from staffloop.core.clock import FixedClock
from tests.integration.support import MigratedDb

pytestmark = pytest.mark.integration

NOW = datetime(2026, 6, 15, 9, 0, tzinfo=ZoneInfo("Europe/Chisinau"))


def test_version_reports_the_migrated_schema_head(migrated_db: MigratedDb) -> None:
    settings = Settings(
        _env_file=None,
        app_env="test",
        secret_key="test-secret-key",
        database_url=migrated_db.engine.url.render_as_string(hide_password=False),
        demo_mode=False,
        offline=True,
        git_sha="abc123",
        build_time="2026-12-18T12:00:00Z",
    )
    app = create_app(settings)
    app.state.clock = FixedClock(NOW)

    with TestClient(app) as client:
        body = client.get("/version").json()

    with migrated_db.engine.connect() as connection:
        head = connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
    assert body == {
        "name": "StaffLoop",
        "version": settings.app_version,
        "spec_version": SPEC_VERSION,
        "api_version": API_VERSION,
        "git_sha": "abc123",
        "build_time": "2026-12-18T12:00:00Z",
        "environment": "demo",
        "schema_version": head,
        "offline": True,
        "ai": "disabled",
    }
