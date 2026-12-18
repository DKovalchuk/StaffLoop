"""Release-tag guard tests."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from tools.check_release_tag import validate_release_tag

pytestmark = pytest.mark.unit


def _git(repo: Path, *args: str) -> str:
    result = subprocess.run(
        ["git", *args],
        cwd=repo,
        check=True,
        capture_output=True,
        text=True,
    )
    return result.stdout.strip()


def _release_repo(
    repo: Path,
    *,
    version: str = "0.2.0",
    changelog: str | None = None,
) -> Path:
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "config", "user.email", "release-test@example.invalid")
    _git(repo, "config", "user.name", "Release Test")
    (repo / "pyproject.toml").write_text(
        f'[project]\nname = "staffloop"\nversion = "{version}"\n',
        encoding="utf-8",
    )
    if changelog is None:
        changelog = (
            "# Changelog\n\n## [Unreleased]\n\n"
            f"## [{version}] - 2026-12-18\n\n### Changed\n\n- test entry\n"
        )
    (repo / "CHANGELOG.md").write_text(changelog, encoding="utf-8")
    _git(repo, "add", ".")
    _git(repo, "commit", "-q", "-m", "initial")
    _git(repo, "update-ref", "refs/remotes/origin/main", "HEAD")
    return repo


def test_release_tag_accepts_a_valid_annotated_tag(tmp_path: Path) -> None:
    repo = _release_repo(tmp_path)
    _git(repo, "tag", "-a", "v0.2.0", "-m", "v0.2.0")

    assert validate_release_tag("v0.2.0", root=repo) == []


def test_release_tag_rejects_a_lightweight_tag(tmp_path: Path) -> None:
    repo = _release_repo(tmp_path)
    _git(repo, "tag", "v0.2.0")

    errors = validate_release_tag("v0.2.0", root=repo)

    assert any("not annotated" in error for error in errors)


def test_release_tag_rejects_a_tag_outside_main(tmp_path: Path) -> None:
    repo = _release_repo(tmp_path)
    _git(repo, "switch", "-q", "-c", "feature")
    (repo / "other.txt").write_text("x", encoding="utf-8")
    _git(repo, "add", "other.txt")
    _git(repo, "commit", "-q", "-m", "other")
    _git(repo, "tag", "-a", "v0.2.0", "-m", "v0.2.0")

    errors = validate_release_tag("v0.2.0", root=repo)

    assert any("ancestor" in error for error in errors)


def test_release_tag_rejects_a_version_mismatch(tmp_path: Path) -> None:
    repo = _release_repo(tmp_path)
    _git(repo, "tag", "-a", "v0.3.0", "-m", "v0.3.0")

    errors = validate_release_tag("v0.3.0", root=repo)

    assert any("does not match [project].version" in error for error in errors)
    assert any("no released section" in error for error in errors)


def test_release_tag_rejects_a_missing_changelog_section(tmp_path: Path) -> None:
    repo = _release_repo(
        tmp_path,
        changelog="# Changelog\n\n## [Unreleased]\n\n### Changed\n\n- unreleased\n",
    )
    _git(repo, "tag", "-a", "v0.2.0", "-m", "v0.2.0")

    errors = validate_release_tag("v0.2.0", root=repo)

    assert any("no released section" in error for error in errors)


def test_release_tag_rejects_an_unknown_tag(tmp_path: Path) -> None:
    repo = _release_repo(tmp_path)

    assert validate_release_tag("v0.2.0", root=repo) == ["tag 'v0.2.0' does not exist"]
