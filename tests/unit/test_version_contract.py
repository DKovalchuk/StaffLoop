"""Runtime version constants must match the specification index."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from staffloop.bootstrap.version import API_VERSION, SPEC_VERSION

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[2]


def test_runtime_spec_version_matches_the_spec_index() -> None:
    text = (ROOT / "SPEC" / "00_INDEX.md").read_text(encoding="utf-8")
    match = re.search(r"^\*\*SPEC_VERSION:\*\*\s+(\S+)", text, re.MULTILINE)

    assert match is not None
    assert match.group(1) == SPEC_VERSION


def test_api_version_is_the_v1_mount() -> None:
    assert API_VERSION == "v1"
