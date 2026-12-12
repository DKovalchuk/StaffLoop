"""The repository quality guards themselves are tested."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[2]


def run(tool: str, path: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(ROOT / "tools" / tool), "--path", str(path)],
        capture_output=True,
        text=True,
        check=False,
    )


def write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def test_test_quality_flags_assertion_free_test(tmp_path: Path) -> None:
    write(
        tmp_path / "test_sample.py",
        """
import pytest

@pytest.mark.unit
def test_without_assertion() -> None:
    value = 1 + 1
""",
    )
    result = run("check_test_quality.py", tmp_path)

    assert result.returncode == 1
    assert "no assertion" in result.stdout


def test_test_quality_flags_missing_marker(tmp_path: Path) -> None:
    write(
        tmp_path / "test_sample.py",
        """
def test_markerless() -> None:
    assert 1 + 1 == 2
""",
    )
    result = run("check_test_quality.py", tmp_path)

    assert result.returncode == 1
    assert "no pytest marker" in result.stdout


def test_test_quality_accepts_a_good_test(tmp_path: Path) -> None:
    write(
        tmp_path / "test_sample.py",
        """
import pytest

pytestmark = pytest.mark.unit

def test_addition() -> None:
    assert 1 + 1 == 2
""",
    )
    result = run("check_test_quality.py", tmp_path)

    assert result.returncode == 0
    assert "test-quality: ok" in result.stdout


def test_clock_guard_flags_wall_clock(tmp_path: Path) -> None:
    write(
        tmp_path / "service.py",
        """
from datetime import datetime

def now() -> datetime:
    return datetime.now()
""",
    )
    result = run("check_clock.py", tmp_path)

    assert result.returncode == 1
    assert "wall clock call datetime.now" in result.stdout


def test_clock_guard_allows_the_clock_adapter(tmp_path: Path) -> None:
    write(
        tmp_path / "core" / "clock.py",
        """
from datetime import datetime

def now() -> datetime:
    return datetime.now()
""",
    )
    result = run("check_clock.py", tmp_path)

    assert result.returncode == 0
    assert "clock-guard: ok" in result.stdout


def test_clock_guard_allows_injected_clock(tmp_path: Path) -> None:
    write(
        tmp_path / "service.py",
        """
class Service:
    def __init__(self, clock: object) -> None:
        self._clock = clock

    def today(self) -> object:
        return self._clock.now()
""",
    )
    result = run("check_clock.py", tmp_path)

    assert result.returncode == 0
