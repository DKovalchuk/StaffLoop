"""PostgreSQL fixtures for integration tests.

Each test gets its own schema, so tests are isolated without creating databases. Alembic runs
against a connection whose ``search_path`` points at that schema.
"""

from __future__ import annotations

from collections.abc import Iterator
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from tests.integration.support import ROOT, MigratedDb, database_url


def _alembic_config(connection: object) -> Config:
    config = Config(str(ROOT / "alembic.ini"))
    config.attributes["connection"] = connection
    return config


@pytest.fixture
def migrated_db() -> Iterator[MigratedDb]:
    """Create an empty schema, migrate it to head, and drop it afterwards."""
    admin = create_engine(database_url(), isolation_level="AUTOCOMMIT")
    schema = f"t_{uuid4().hex[:12]}"
    with admin.connect() as connection:
        connection.execute(text(f'CREATE SCHEMA "{schema}"'))

    url = make_url(database_url()).set(
        query={"options": f"-csearch_path={schema}"},
    )
    engine = create_engine(url)
    try:
        with engine.connect() as connection:
            command.upgrade(_alembic_config(connection), "head")
            connection.commit()
        yield MigratedDb(engine=engine, schema=schema)
    finally:
        engine.dispose()
        with admin.connect() as connection:
            connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        admin.dispose()
