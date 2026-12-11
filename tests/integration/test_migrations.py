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

CANONICAL_TABLE_COUNT = 41


def test_single_head() -> None:
    script = ScriptDirectory.from_config(Config(str(ROOT / "alembic.ini")))
    assert script.get_heads() == ["0001"]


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

    assert version == "0001"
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
