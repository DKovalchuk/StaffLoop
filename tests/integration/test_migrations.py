"""Initial migration creates the canonical schema and drops it cleanly."""

from __future__ import annotations

from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from tests.integration.support import ROOT, MigratedDb, database_url

pytestmark = pytest.mark.integration

CANONICAL_TABLE_COUNT = 59


def test_single_head() -> None:
    script = ScriptDirectory.from_config(Config(str(ROOT / "alembic.ini")))
    assert script.get_heads() == ["0003"]


def test_upgrade_creates_every_canonical_table(migrated_db: MigratedDb) -> None:
    with migrated_db.engine.connect() as connection:
        tables = connection.execute(
            text("SELECT table_name FROM information_schema.tables WHERE table_schema = :schema"),
            {"schema": migrated_db.schema},
        ).scalars()
        names = set(tables)
        version = connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
        triggers = connection.execute(
            text(
                "SELECT count(*) FROM pg_trigger t "
                "JOIN pg_class c ON c.oid = t.tgrelid "
                "JOIN pg_namespace n ON n.oid = c.relnamespace "
                "WHERE NOT t.tgisinternal AND n.nspname = :schema"
            ),
            {"schema": migrated_db.schema},
        ).scalar_one()

    assert version == "0003"
    assert len(names - {"alembic_version"}) == CANONICAL_TABLE_COUNT
    assert {"organizations", "employees", "audit_logs", "outbox_events"} <= names
    assert triggers == 3


def test_downgrade_removes_the_schema() -> None:
    admin = create_engine(database_url(), isolation_level="AUTOCOMMIT")
    schema = f"t_{uuid4().hex[:12]}"
    with admin.connect() as connection:
        connection.execute(text(f'CREATE SCHEMA "{schema}"'))
    url = make_url(database_url()).set(query={"options": f"-csearch_path={schema}"})
    engine = create_engine(url)
    try:
        with engine.connect() as connection:
            config = Config(str(ROOT / "alembic.ini"))
            config.attributes["connection"] = connection
            command.upgrade(config, "head")
            connection.commit()
        with engine.connect() as connection:
            config = Config(str(ROOT / "alembic.ini"))
            config.attributes["connection"] = connection
            command.downgrade(config, "base")
            connection.commit()
        with engine.connect() as connection:
            remaining = set(
                connection.execute(
                    text(
                        "SELECT table_name FROM information_schema.tables "
                        "WHERE table_schema = :schema"
                    ),
                    {"schema": schema},
                ).scalars()
            )
        assert remaining == {"alembic_version"}
    finally:
        engine.dispose()
        with admin.connect() as connection:
            connection.execute(text(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE'))
        admin.dispose()


def test_v2_identity_and_reference_shape(migrated_db: MigratedDb) -> None:
    with migrated_db.engine.connect() as connection:
        user_columns = set(
            connection.execute(
                text(
                    "SELECT column_name FROM information_schema.columns "
                    "WHERE table_schema = :schema AND table_name = 'users'"
                ),
                {"schema": migrated_db.schema},
            ).scalars()
        )
        check_names = set(
            connection.execute(
                text(
                    "SELECT conname FROM pg_constraint c "
                    "JOIN pg_class t ON t.oid = c.conrelid "
                    "JOIN pg_namespace n ON n.oid = t.relnamespace "
                    "WHERE n.nspname = :schema AND c.contype = 'c'"
                ),
                {"schema": migrated_db.schema},
            ).scalars()
        )
        locale_count = connection.execute(text("SELECT count(*) FROM locales")).scalar_one()
        pay_codes = connection.execute(text("SELECT count(*) FROM pay_codes")).scalar_one()
        token_columns = set(
            connection.execute(
                text(
                    "SELECT column_name FROM information_schema.columns "
                    "WHERE table_schema = :schema AND table_name = 'agent_tokens'"
                ),
                {"schema": migrated_db.schema},
            ).scalars()
        )

    assert {"status", "preferred_locale", "is_demo", "is_active"} <= user_columns
    assert not {"email", "password_hash", "role"} & user_columns
    assert "ck_requests_status" not in check_names
    assert "ck_absence_types_code" not in check_names
    assert "scopes" not in token_columns
    assert locale_count == 3
    assert pay_codes == 9


def test_v3_coverage_requirement_scope_columns(migrated_db: MigratedDb) -> None:
    with migrated_db.engine.connect() as connection:
        columns = {
            row.column_name: row
            for row in connection.execute(
                text(
                    "SELECT column_name, is_nullable, column_default "
                    "FROM information_schema.columns "
                    "WHERE table_schema = :schema AND table_name = 'coverage_requirements'"
                ),
                {"schema": migrated_db.schema},
            ).mappings()
        }

    assert {"applies_on", "days_of_week", "includes_holidays"} <= set(columns)
    assert columns["applies_on"].is_nullable == "NO"
    assert columns["days_of_week"].is_nullable == "YES"
    assert columns["includes_holidays"].is_nullable == "NO"
    assert "'working_days'" in (columns["applies_on"].column_default or "")
    assert "false" in (columns["includes_holidays"].column_default or "")


def test_v3_upgrades_a_v2_database_with_existing_coverage_rows() -> None:
    admin = create_engine(database_url(), isolation_level="AUTOCOMMIT")
    schema = f"t_{uuid4().hex[:12]}"
    with admin.connect() as connection:
        connection.execute(text(f'CREATE SCHEMA "{schema}"'))
    url = make_url(database_url()).set(query={"options": f"-csearch_path={schema}"})
    engine = create_engine(url)
    organization_id = uuid4()
    org_unit_id = uuid4()
    requirement_id = uuid4()
    try:
        with engine.connect() as connection:
            config = Config(str(ROOT / "alembic.ini"))
            config.attributes["connection"] = connection
            command.upgrade(config, "0002")
            connection.commit()
        with engine.connect() as connection:
            connection.execute(
                text(
                    "INSERT INTO organizations "
                    "(id, code, name, legal_name, country_code) "
                    "VALUES (:id, 'ORG-TEST', 'Test', 'Test SRL', 'MD')"
                ),
                {"id": organization_id},
            )
            connection.execute(
                text(
                    "INSERT INTO org_units "
                    "(id, organization_id, code, name, unit_type, path) "
                    "VALUES (:id, :organization_id, 'UNIT-TEST', 'Test', 'department', :path)"
                ),
                {
                    "id": org_unit_id,
                    "organization_id": organization_id,
                    "path": f"/{organization_id}/",
                },
            )
            connection.execute(
                text(
                    "INSERT INTO coverage_requirements "
                    "(id, organization_id, org_unit_id, code, name, scope, severity, "
                    "effective_from) "
                    "VALUES (:id, :organization_id, :org_unit_id, 'COV-TEST', 'Test', "
                    "'org_unit', 'hard', '2026-01-01')"
                ),
                {
                    "id": requirement_id,
                    "organization_id": organization_id,
                    "org_unit_id": org_unit_id,
                },
            )
            connection.commit()
        with engine.connect() as connection:
            config = Config(str(ROOT / "alembic.ini"))
            config.attributes["connection"] = connection
            command.upgrade(config, "head")
            connection.commit()
        with engine.connect() as connection:
            row = (
                connection.execute(
                    text(
                        "SELECT applies_on, days_of_week, includes_holidays "
                        "FROM coverage_requirements WHERE id = :id"
                    ),
                    {"id": requirement_id},
                )
                .mappings()
                .one()
            )
        assert row["applies_on"] == "working_days"
        assert row["days_of_week"] is None
        assert row["includes_holidays"] is False
    finally:
        engine.dispose()
        with admin.connect() as connection:
            connection.execute(text(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE'))
        admin.dispose()
