"""JSON logging configuration: processors, clock timestamp, renderer and idempotency."""

from __future__ import annotations

import json
import logging
from collections.abc import Iterator
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

import pytest
import structlog

from staffloop.bootstrap.app import create_app
from staffloop.bootstrap.logging import configure_logging
from staffloop.bootstrap.settings import Settings
from staffloop.core.clock import FixedClock

pytestmark = pytest.mark.unit

NOW = datetime(2026, 6, 15, 9, 0, tzinfo=ZoneInfo("Europe/Chisinau"))
UTC_TIMESTAMP = "2026-06-15T06:00:00Z"


def _settings(**overrides: Any) -> Settings:
    values: dict[str, Any] = {
        "_env_file": None,
        "app_env": "test",
        "secret_key": "test-secret-key",
        "database_url": "",
        "offline": True,
    }
    values.update(overrides)
    return Settings(**values)


def _json_lines(output: str) -> list[dict[str, Any]]:
    return [json.loads(line) for line in output.splitlines() if line.strip()]


def _line(output: str, *, action: str) -> dict[str, Any]:
    matches = [item for item in _json_lines(output) if item.get("action") == action]
    assert len(matches) == 1, matches
    return matches[0]


@pytest.fixture(autouse=True)
def _reset_logging() -> Iterator[None]:
    root = logging.getLogger()
    level = root.level
    yield
    structlog.reset_defaults()
    for handler in list(root.handlers):
        if getattr(handler, "_staffloop_json_handler", False):
            root.removeHandler(handler)
    root.setLevel(level)


def test_configure_logging_emits_json_with_required_fields(
    capsys: pytest.CaptureFixture[str],
) -> None:
    settings = _settings()
    configure_logging(settings, lambda: FixedClock(NOW))

    structlog.get_logger("unit").info(
        "test event",
        request_id="request-12345678",
        correlation_id="8f14e45f-ea2a-4c5e-9d3b-3a0c5c5f1a11",
        trace_id="request-12345678",
        actor_id=None,
        action="test.action",
        outcome="success",
        duration_ms=1.5,
        error_code=None,
    )

    line = _line(capsys.readouterr().out, action="test.action")
    assert line["timestamp"] == UTC_TIMESTAMP
    assert line["level"] == "info"
    assert line["version"] == settings.app_version
    assert line["service"] == settings.app_name
    assert line["environment"] == "test"
    assert line["event"] == "test event"
    assert line["request_id"] == "request-12345678"
    assert line["correlation_id"] == "8f14e45f-ea2a-4c5e-9d3b-3a0c5c5f1a11"
    assert line["trace_id"] == "request-12345678"
    assert line["actor_id"] is None
    assert line["outcome"] == "success"
    assert line["duration_ms"] == 1.5
    assert line["error_code"] is None


def test_pretty_renderer_requires_an_explicit_format(
    capsys: pytest.CaptureFixture[str],
) -> None:
    configure_logging(_settings(log_format="pretty"), lambda: FixedClock(NOW))

    structlog.get_logger("unit").info("pretty line")

    output = capsys.readouterr().out.strip()
    assert "pretty line" in output
    with pytest.raises(json.JSONDecodeError):
        json.loads(output)


def test_configure_logging_replaces_its_own_handler(
    capsys: pytest.CaptureFixture[str],
) -> None:
    settings = _settings()
    configure_logging(settings, lambda: FixedClock(NOW))
    configure_logging(settings, lambda: FixedClock(NOW))

    structlog.get_logger("unit").info("once")

    output = capsys.readouterr().out
    assert output.count('"once"') == 1


def test_settings_default_to_json_and_unknown_git_sha() -> None:
    settings = Settings(_env_file=None)

    assert settings.log_format == "json"
    assert settings.git_sha == "unknown"


def test_settings_read_log_format_and_git_sha_from_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("LOG_FORMAT", "pretty")
    monkeypatch.setenv("GIT_SHA", "deadbeef")

    settings = Settings(_env_file=None)

    assert settings.log_format == "pretty"
    assert settings.git_sha == "deadbeef"


def test_startup_log_reports_unknown_migration_without_a_database(
    capsys: pytest.CaptureFixture[str],
) -> None:
    app = create_app(_settings(demo_mode=False))

    line = _line(capsys.readouterr().out, action="app.startup")
    assert app.state.settings.git_sha == "unknown"
    assert line["migration_head"] == "unknown"
    assert line["git_sha"] == "unknown"
    assert line["offline"] is True
    assert line["scheduler_enabled"] is False
    assert isinstance(line["policy_versions"], list)
    assert line["policy_versions"]
