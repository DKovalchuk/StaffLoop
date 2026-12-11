"""FastAPI application factory."""

from __future__ import annotations

from fastapi import FastAPI

from staffloop.bootstrap.settings import Settings, get_settings
from staffloop.infrastructure.db import build_engine
from staffloop.interfaces.api.health import router as health_router


def create_app(settings: Settings | None = None) -> FastAPI:
    """Build the application. Uvicorn uses this as a factory."""
    resolved = settings or get_settings()
    app = FastAPI(title=resolved.app_name, version=resolved.app_version)
    app.state.settings = resolved
    app.state.engine = build_engine(resolved.database_url) if resolved.database_url else None
    app.include_router(health_router)

    @app.get("/", tags=["web"])
    def root() -> dict[str, str]:
        return {
            "name": resolved.app_name,
            "version": resolved.app_version,
            "status": "scaffold",
        }

    return app
