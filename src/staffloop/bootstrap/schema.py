"""Database schema identity for startup logs and the version endpoint."""

from __future__ import annotations

from sqlalchemy import Engine, text


def migration_head(engine: Engine | None) -> str:
    """Return the current Alembic revision, or ``unknown`` without a readable database."""
    if engine is None:
        return "unknown"
    try:
        with engine.connect() as connection:
            revision = connection.execute(
                text("SELECT version_num FROM alembic_version")
            ).scalar_one_or_none()
    except Exception:  # pragma: no cover - must survive an unavailable database
        return "unknown"
    return str(revision) if revision else "unknown"
