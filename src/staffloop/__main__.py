"""Process entry point: JSON logs only, no uvicorn text logging configuration."""

from __future__ import annotations

import argparse
from zoneinfo import ZoneInfo

import uvicorn

from staffloop.bootstrap.logging import configure_logging
from staffloop.bootstrap.settings import get_settings
from staffloop.core.clock import SystemClock


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Run the StaffLoop ASGI application")
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--reload", action="store_true")
    args = parser.parse_args(argv)
    settings = get_settings()
    # A JSON handler exists before the app factory runs, so uvicorn's own records are JSON.
    configure_logging(settings, lambda: SystemClock(ZoneInfo(settings.business_timezone)))
    uvicorn.run(
        "staffloop.bootstrap.app:create_app",
        factory=True,
        host=args.host,
        port=args.port,
        log_config=None,
        access_log=False,
        reload=args.reload,
    )


if __name__ == "__main__":
    main()
