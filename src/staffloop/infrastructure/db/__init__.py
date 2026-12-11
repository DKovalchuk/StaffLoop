"""Database adapters: engine, sessions, tables, and base metadata."""

from staffloop.infrastructure.db.engine import build_engine

__all__ = ["build_engine"]
