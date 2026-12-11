"""Database engine construction.

The engine is created by the application factory and stored on app.state. Domain code never
imports this module; repositories in later tasks depend on the SQLAlchemy port.
"""

from __future__ import annotations

from sqlalchemy import Engine, create_engine


def build_engine(database_url: str) -> Engine:
    """Build a synchronous SQLAlchemy engine with pre-ping enabled."""
    return create_engine(database_url, pool_pre_ping=True, future=True)
