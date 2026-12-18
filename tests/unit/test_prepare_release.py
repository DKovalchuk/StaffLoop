"""Release-preparation tool tests."""

from __future__ import annotations

from pathlib import Path

import pytest

from tools import prepare_release as prep

pytestmark = pytest.mark.unit


def test_roll_changelog_moves_the_unreleased_entries() -> None:
    text = (
        "# Changelog\n\n## [Unreleased]\n\n### Changed\n\n- new entry\n\n"
        "## [0.2.0] - 2026-12-18\n\n### Added\n\n- old entry\n"
    )

    rolled = prep.roll_changelog_text(text, "0.3.0", "2026-12-19")

    assert "## [Unreleased]\n\n## [0.3.0] - 2026-12-19\n\n### Changed\n\n- new entry" in rolled
    assert "## [0.2.0] - 2026-12-18\n\n### Added\n\n- old entry" in rolled
    assert rolled.count("- new entry") == 1


def test_roll_changelog_rejects_an_empty_unreleased_section() -> None:
    text = "# Changelog\n\n## [Unreleased]\n\n## [0.2.0] - 2026-12-18\n\n- old\n"

    with pytest.raises(prep.ReleaseError, match="empty"):
        prep.roll_changelog_text(text, "0.3.0", "2026-12-19")


def test_roll_changelog_requires_the_unreleased_heading() -> None:
    with pytest.raises(prep.ReleaseError, match="Unreleased"):
        prep.roll_changelog_text("# Changelog\n\n## [0.2.0] - 2026-12-18\n", "0.3.0", "2026-12-19")


def test_semver_versions_order_prereleases() -> None:
    assert prep.version_key("0.2.0") < prep.version_key("0.2.1")
    assert prep.version_key("0.3.0-rc.1") < prep.version_key("0.3.0")
    assert prep.version_key("0.2.0-rc.2") > prep.version_key("0.2.0-rc.1")


def test_invalid_version_and_date_are_rejected() -> None:
    with pytest.raises(prep.ReleaseError, match="SemVer"):
        prep.validate_version("v0.3.0")
    with pytest.raises(prep.ReleaseError, match="SemVer"):
        prep.validate_version("0.3.0+build")
    with pytest.raises(prep.ReleaseError, match="date"):
        prep.validate_date("2026-13-01")


def test_prepare_creates_the_release_branch_and_commit(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repo = tmp_path
    (repo / "pyproject.toml").write_text('[project]\nversion = "0.2.0"\n', encoding="utf-8")
    (repo / "CHANGELOG.md").write_text(
        "# Changelog\n\n## [Unreleased]\n\n### Changed\n\n- new entry\n",
        encoding="utf-8",
    )
    (repo / "uv.lock").write_text("", encoding="utf-8")
    calls: list[tuple[str, ...]] = []

    def fake_git(*args: str, root: Path = repo) -> str:
        calls.append(args)
        if args[:2] == ("branch", "--show-current"):
            return "main"
        if args[:1] == ("status",):
            return ""
        return ""

    def fake_bump(version: str, root: Path = repo) -> None:
        calls.append(("bump", version))
        (root / "pyproject.toml").write_text(
            f'[project]\nversion = "{version}"\n', encoding="utf-8"
        )

    def fake_lock(version: str, root: Path = repo) -> None:
        calls.append(("lock", version))

    monkeypatch.setattr(prep, "git", fake_git)
    monkeypatch.setattr(prep, "bump_version", fake_bump)
    monkeypatch.setattr(prep, "update_lock", fake_lock)

    branch = prep.prepare("0.3.0", "2026-12-19", root=repo)

    assert branch == "chore/release-0.3.0"
    assert ("switch", "-c", "chore/release-0.3.0") in calls
    assert ("bump", "0.3.0") in calls
    assert ("lock", "0.3.0") in calls
    assert ("add", "pyproject.toml", "uv.lock", "CHANGELOG.md") in calls
    assert ("commit", "-m", "chore(release): 0.3.0") in calls
    rolled = (repo / "CHANGELOG.md").read_text(encoding="utf-8")
    assert "## [Unreleased]" in rolled
    assert "## [0.3.0] - 2026-12-19" in rolled


def test_prepare_rejects_a_version_that_does_not_increase(tmp_path: Path) -> None:
    repo = tmp_path
    (repo / "pyproject.toml").write_text('[project]\nversion = "0.2.0"\n', encoding="utf-8")

    with pytest.raises(prep.ReleaseError, match="greater"):
        prep.prepare("0.2.0", "2026-12-19", root=repo)


def test_prepare_refuses_a_dirty_working_tree(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repo = tmp_path
    (repo / "pyproject.toml").write_text('[project]\nversion = "0.2.0"\n', encoding="utf-8")

    def fake_git(*args: str, root: Path = repo) -> str:
        if args[:2] == ("branch", "--show-current"):
            return "main"
        if args[:1] == ("status",):
            return " M pyproject.toml"
        return ""

    monkeypatch.setattr(prep, "git", fake_git)

    with pytest.raises(prep.ReleaseError, match="not clean"):
        prep.prepare("0.3.0", "2026-12-19", root=repo)
