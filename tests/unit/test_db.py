"""Database adapter smoke test."""

from __future__ import annotations

import pytest
from sqlalchemy import text

from staffloop.infrastructure.db import build_engine


@pytest.mark.unit
def test_build_engine_and_trivial_query() -> None:
    engine = build_engine("sqlite+pysqlite:///:memory:")
    try:
        with engine.connect() as connection:
            assert connection.execute(text("SELECT 1")).scalar_one() == 1
    finally:
        engine.dispose()
