"""Helpers shared by PostgreSQL integration tests."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import Engine

from staffloop.bootstrap.settings import get_settings

ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class MigratedDb:
    """A migrated schema and an engine bound to it."""

    engine: Engine
    schema: str


def database_url() -> str:
    """Test database URL, falling back to the configured development database."""
    return (
        os.getenv("TEST_DATABASE_URL") or os.getenv("DATABASE_URL") or get_settings().database_url
    )
