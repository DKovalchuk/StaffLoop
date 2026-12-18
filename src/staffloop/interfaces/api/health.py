"""Operational HTTP endpoints: health, readiness, version and metrics."""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, Response
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from sqlalchemy import text

from staffloop.bootstrap.schema import migration_head
from staffloop.bootstrap.settings import Settings
from staffloop.bootstrap.version import API_VERSION, SPEC_VERSION

router = APIRouter(tags=["ops"])


@router.get("/healthz")
def healthz() -> dict[str, str]:
    """Liveness: the process is up. It does not prove database readiness."""
    return {"status": "ok"}


@router.get("/readyz")
def readyz(request: Request) -> JSONResponse:
    """Readiness: the database answers a trivial query when configured."""
    engine = request.app.state.engine
    if engine is None:
        return JSONResponse({"status": "ready", "checks": {"db": "not_configured"}})
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
    except Exception:  # pragma: no cover - exercised by the integration failure test
        return JSONResponse(
            {"status": "not_ready", "checks": {"db": "fail"}},
            status_code=503,
        )
    return JSONResponse({"status": "ready", "checks": {"db": "ok"}})


@router.get("/version")
def version(request: Request) -> dict[str, object]:
    """Return the build identity without secrets."""
    settings: Settings = request.app.state.settings
    return {
        "name": settings.app_name,
        "version": settings.app_version,
        "spec_version": SPEC_VERSION,
        "api_version": API_VERSION,
        "git_sha": settings.git_sha,
        "build_time": settings.build_time,
        "environment": settings.environment,
        "schema_version": migration_head(getattr(request.app.state, "engine", None)),
        "offline": settings.offline,
        "ai": settings.ai_status,
    }


@router.get("/metrics")
def metrics() -> Response:
    """Prometheus text exposition."""
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)
