"""Cold-start gate for the scale-to-zero Azure demo.

The container app has no always-on replica.  Its first request starts this
process, which exposes a tiny status API immediately, initialises the
ephemeral PostgreSQL sidecar, and only then hands the port to the normal
uvicorn application.
"""

from __future__ import annotations

import contextlib
import json
import logging
import os
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

from sqlalchemy import text

from staffloop.bootstrap.settings import Settings, get_settings
from staffloop.infrastructure.db import build_engine

LOGGER = logging.getLogger(__name__)
OPS_PATHS = frozenset({"/healthz", "/readyz", "/wake-status"})
STAGE_STARTING = "starting"
STAGE_DB = "db"
STAGE_MIGRATING = "migrating"
STAGE_SEEDING = "seeding"
STAGE_STARTING_APP = "starting_app"
STAGE_READY = "ready"
STAGE_FAILED = "failed"


@dataclass
class ColdStartState:
    """Shared, thread-safe status read by the wait-page HTTP handler."""

    stage: str = STAGE_STARTING
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def update(self, stage: str) -> None:
        with self._lock:
            self.stage = stage

    def snapshot(self) -> str:
        with self._lock:
            return self.stage


class WaitHTTPServer(ThreadingHTTPServer):
    """HTTP server that serves status while the real app is not ready yet."""

    daemon_threads = True
    allow_reuse_address = True

    state: ColdStartState
    wait_page_url: str


class WaitRequestHandler(BaseHTTPRequestHandler):
    """Minimal JSON/status API; the static page performs the user-facing UI."""

    server_version = "StaffLoopColdStart/1.0"

    def do_GET(self) -> None:
        server = self.server
        assert isinstance(server, WaitHTTPServer)
        path = urlparse(self.path).path
        if path == "/healthz":
            self._json(200, {"status": "ok"})
        elif path == "/readyz":
            stage = server.state.snapshot()
            if stage == STAGE_READY:
                self._json(200, {"status": "ready", "checks": {"db": "ok"}})
            else:
                self._json(
                    503,
                    {"status": "not_ready", "checks": {"db": stage}},
                )
        elif path == "/wake-status":
            stage = server.state.snapshot()
            self._json(
                200,
                {"status": STAGE_READY if stage == STAGE_READY else "not_ready", "stage": stage},
            )
        elif path == "/":
            if server.wait_page_url:
                self.send_response(302)
                self.send_header("Location", server.wait_page_url)
                self.send_header("Content-Length", "0")
                self.end_headers()
            else:
                self._json(503, {"status": "not_ready", "stage": server.state.snapshot()})
        else:
            self._json(404, {"status": "not_found"})

    def _json(self, status: int, payload: dict[str, object]) -> None:
        body = json.dumps(payload, separators=(",", ":")).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        with contextlib.suppress(BrokenPipeError):
            self.wfile.write(body)

    def log_message(self, format: str, *args: object) -> None:  # noqa: A002
        """Silence the standard stderr access log during cold start."""


def create_wait_server(
    host: str,
    port: int,
    state: ColdStartState,
    wait_page_url: str,
) -> WaitHTTPServer:
    """Create (and bind) the pre-application status server."""
    server = WaitHTTPServer((host, port), WaitRequestHandler)
    server.state = state
    server.wait_page_url = wait_page_url
    return server


def wait_for_database(
    database_url: str,
    *,
    timeout: float = 180.0,
    interval: float = 2.0,
) -> None:
    """Wait until PostgreSQL accepts a trivial query; do not log the URL."""
    if not database_url:
        raise RuntimeError("DATABASE_URL is not configured")
    deadline = time.monotonic() + timeout
    last_error: Exception | None = None
    while True:
        engine = build_engine(database_url)
        try:
            with engine.connect() as connection:
                connection.execute(text("SELECT 1"))
            return
        except Exception as exc:  # pragma: no cover - retried until timeout
            last_error = exc
        finally:
            engine.dispose()
        if time.monotonic() >= deadline:
            raise TimeoutError("PostgreSQL did not become ready") from last_error
        time.sleep(interval)


def run_command(command: Sequence[str]) -> None:
    """Run an idempotent init command without logging its output."""
    subprocess.run(
        list(command),
        check=True,
        env=os.environ.copy(),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def initialize(
    state: ColdStartState,
    settings: Settings,
    *,
    wait_for_database_fn: Callable[[str], None] = wait_for_database,
    run_command_fn: Callable[[Sequence[str]], None] = run_command,
) -> None:
    """Initialise the ephemeral database and report each visible stage."""
    state.update(STAGE_DB)
    wait_for_database_fn(settings.database_url)
    state.update(STAGE_MIGRATING)
    run_command_fn([sys.executable, "-m", "alembic", "upgrade", "head"])
    state.update(STAGE_SEEDING)
    for module in (
        "staffloop.bootstrap.seed",
        "staffloop.bootstrap.documents_registry",
        "staffloop.bootstrap.demo_document",
    ):
        run_command_fn([sys.executable, "-m", module])
    state.update(STAGE_STARTING_APP)


def run_app(port: int) -> None:
    """Start the normal StaffLoop ASGI application on the same port."""
    from staffloop.__main__ import main as run_staffloop

    run_staffloop(["--host", "0.0.0.0", "--port", str(port)])


def main() -> int:
    settings = get_settings()
    port = int(os.environ.get("PORT", "8000"))
    state = ColdStartState()
    server = create_wait_server("0.0.0.0", port, state, settings.wait_page_url)
    thread = threading.Thread(target=server.serve_forever, name="coldstart-http", daemon=True)
    thread.start()
    try:
        initialize(state, settings)
    except Exception as exc:  # noqa: BLE001
        LOGGER.error("cold_start_failed", extra={"error_type": type(exc).__name__})
        state.update(STAGE_FAILED)
        time.sleep(10)
        server.shutdown()
        server.server_close()
        return 1

    server.shutdown()
    server.server_close()
    thread.join(timeout=5)
    run_app(port)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
