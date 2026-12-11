"""PostgreSQL integration smoke test (runs in CI with a service container)."""

from __future__ import annotations

import os

import pytest
from sqlalchemy import text

from staffloop.infrastructure.db import build_engine

pytestmark = pytest.mark.integration


@pytest.mark.skipif(
    not os.getenv("TEST_DATABASE_URL"),
    reason="TEST_DATABASE_URL is not set; start compose or run in CI",
)
def test_postgres_answers_select_one() -> None:
    url = os.environ["TEST_DATABASE_URL"]
    engine = build_engine(url)
    try:
        with engine.connect() as connection:
            assert connection.execute(text("SELECT 1")).scalar_one() == 1
    finally:
        engine.dispose()
