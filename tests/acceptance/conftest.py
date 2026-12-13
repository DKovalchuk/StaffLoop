"""PostgreSQL fixture for acceptance scenarios that need the real schema and demo seed."""

from __future__ import annotations

from collections.abc import Iterator
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from staffloop.bootstrap.seed.runner import seed_all
from tests.integration.support import ROOT, MigratedDb, database_url


@pytest.fixture
def migrated_db() -> Iterator[MigratedDb]:
    """Create an empty schema, migrate it to head, seed the demo, drop it afterwards."""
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
        seed_all(engine)
        yield MigratedDb(engine=engine, schema=schema)
    finally:
        engine.dispose()
        with admin.connect() as connection:
            connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        admin.dispose()


@pytest.fixture
def seeded(migrated_db: MigratedDb) -> MigratedDb:
    """Alias for the seeded acceptance schema used by the AC-05/AC-06 scenarios."""
    return migrated_db
