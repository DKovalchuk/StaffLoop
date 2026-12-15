"""Cold-start status server and initialisation sequencing."""

from __future__ import annotations

import threading
from collections.abc import Sequence

import httpx
import pytest

from staffloop.bootstrap.coldstart import (
    STAGE_DB,
    STAGE_STARTING_APP,
    ColdStartState,
    create_wait_server,
    initialize,
)
from staffloop.bootstrap.settings import Settings


@pytest.mark.unit
def test_coldstart_server_reports_status_and_cors() -> None:
    state = ColdStartState()
    server = create_wait_server("127.0.0.1", 0, state, "https://wait.example/")
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_address[1]}"
    try:
        assert httpx.get(f"{base}/healthz").json() == {"status": "ok"}
        ready = httpx.get(f"{base}/readyz")
        assert ready.status_code == 503
        assert ready.json() == {"status": "not_ready", "checks": {"db": "starting"}}
        assert ready.headers["access-control-allow-origin"] == "*"
        assert ready.headers["cache-control"] == "no-store"

        state.update(STAGE_DB)
        status = httpx.get(f"{base}/wake-status").json()
        assert status == {"status": "not_ready", "stage": "db"}

        redirect = httpx.get(f"{base}/", follow_redirects=False)
        assert redirect.status_code == 302
        assert redirect.headers["location"] == "https://wait.example/"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


@pytest.mark.unit
def test_coldstart_reports_ready_after_initialisation(settings: Settings) -> None:
    state = ColdStartState()
    seen: list[str] = []
    stages: list[str] = []

    def fake_wait(database_url: str) -> None:
        stages.append(state.snapshot())
        seen.append(f"wait:{database_url}")

    def fake_run(command: Sequence[str]) -> None:
        stages.append(state.snapshot())
        seen.append("run:" + " ".join(command[2:]))

    initialize(
        state,
        settings,
        wait_for_database_fn=fake_wait,
        run_command_fn=fake_run,
    )

    assert seen[0] == f"wait:{settings.database_url}"
    assert seen[1] == "run:alembic upgrade head"
    assert seen[2] == "run:staffloop.bootstrap.seed"
    assert seen[3] == "run:staffloop.bootstrap.documents_registry"
    assert seen[4] == "run:staffloop.bootstrap.demo_document"
    assert stages == ["db", "migrating", "seeding", "seeding", "seeding"]
    assert state.snapshot() == STAGE_STARTING_APP
