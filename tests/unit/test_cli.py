"""CLI smoke test."""

from __future__ import annotations

import pytest

from staffloop.interfaces import cli


@pytest.mark.unit
def test_cli_returns_success(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main() == 0
    assert "StaffLoop scaffold" in capsys.readouterr().out
