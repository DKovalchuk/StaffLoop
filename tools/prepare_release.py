#!/usr/bin/env python3
"""Prepare a StaffLoop release PR from the curated changelog.

The lead runs this from a clean ``main``. It creates ``chore/release-<version>``,
bumps ``[project].version`` through Commitizen's PEP 621 provider, refreshes the
root workspace entry in ``uv.lock``, moves the curated ``Unreleased`` changelog
entries under ``## [<version>] - YYYY-MM-DD``, and commits the result. It never
pushes, tags, creates a GitHub Release, or promotes an image.
"""

from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import sys
import tomllib
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
UNRELEASED = "## [Unreleased]"
BUSINESS_TIMEZONE = "Europe/Chisinau"
SEMVER_RE = re.compile(
    r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)"
    r"(?:-((?:0|[1-9]\d*|\d*[A-Za-z-][0-9A-Za-z-]*)"
    r"(?:\.(?:0|[1-9]\d*|\d*[A-Za-z-][0-9A-Za-z-]*))*))?$"
)


class ReleaseError(RuntimeError):
    """Raised when release preparation cannot proceed safely."""


def run(command: list[str], *, root: Path = ROOT) -> str:
    """Run a command in the repository and return stripped stdout."""
    result = subprocess.run(
        command,
        cwd=root,
        check=False,
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        detail = result.stderr.strip() or result.stdout.strip()
        raise ReleaseError(f"command failed ({result.returncode}): {' '.join(command)}\n{detail}")
    return result.stdout.strip()


def git(*args: str, root: Path = ROOT) -> str:
    """Run git in the repository and return stripped stdout."""
    return run(["git", *args], root=root)


def validate_version(version: str) -> None:
    """Accept SemVer 2.0 products without build metadata."""
    if SEMVER_RE.fullmatch(version) is None:
        raise ReleaseError(f"invalid SemVer product version: {version!r}")


def version_key(version: str) -> tuple[object, ...]:
    """Return a SemVer ordering key, including pre-release identifiers."""
    core, _, prerelease = version.partition("-")
    major, minor, patch = (int(part) for part in core.split("."))
    if not prerelease:
        return (major, minor, patch, 1, ())
    identifiers: list[tuple[int, object]] = []
    for identifier in prerelease.split("."):
        if identifier.isdigit():
            identifiers.append((0, int(identifier)))
        else:
            identifiers.append((1, identifier))
    return (major, minor, patch, 0, tuple(identifiers))


def validate_date(value: str) -> None:
    """Require an ISO calendar date for the released changelog heading."""
    try:
        parsed = date.fromisoformat(value)
    except ValueError as exc:
        raise ReleaseError(f"invalid release date: {value!r}") from exc
    if parsed.isoformat() != value:
        raise ReleaseError(f"invalid release date: {value!r}")


def release_date() -> str:
    """Return today's date in the project's business timezone."""
    return datetime.now(ZoneInfo(BUSINESS_TIMEZONE)).date().isoformat()


def project_version(root: Path = ROOT) -> str:
    """Read ``[project].version`` from pyproject.toml."""
    try:
        data = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))
        value = data["project"]["version"]
    except (OSError, tomllib.TOMLDecodeError, KeyError, TypeError) as exc:
        raise ReleaseError(f"cannot read [project].version: {exc}") from exc
    if not isinstance(value, str):
        raise ReleaseError("[project].version must be a string")
    return value


def ensure_release_start(root: Path = ROOT) -> None:
    """Require a clean tracked tree on main before creating a release branch."""
    branch = git("branch", "--show-current", root=root)
    if branch != "main":
        raise ReleaseError(f"release preparation must start on main, not {branch or 'detached'}")
    if git("status", "--porcelain", "--untracked-files=no", root=root):
        raise ReleaseError("tracked working tree is not clean")


def roll_changelog_text(text: str, version: str, release_on: str) -> str:
    """Move the curated Unreleased entries under a new version heading."""
    start = text.find(UNRELEASED)
    if start == -1:
        raise ReleaseError("CHANGELOG.md has no ## [Unreleased] section")
    if start > 0 and text[start - 1] != "\n":
        raise ReleaseError("CHANGELOG.md has no ## [Unreleased] heading at line start")
    content_start = start + len(UNRELEASED)
    while content_start < len(text) and text[content_start] in "\r\n":
        content_start += 1
    next_heading = re.search(r"(?m)^## \[", text[content_start:])
    if next_heading is None:
        entries = text[content_start:].strip()
        tail = ""
    else:
        heading_start = content_start + next_heading.start()
        entries = text[content_start:heading_start].strip()
        tail = text[heading_start:]
    if not entries:
        raise ReleaseError("CHANGELOG.md Unreleased section is empty")
    result = f"{text[:start]}{UNRELEASED}\n\n## [{version}] - {release_on}\n\n{entries}\n"
    if tail:
        result += f"\n{tail.lstrip(chr(10))}"
    return result


def roll_changelog(root: Path, version: str, release_on: str) -> None:
    """Update CHANGELOG.md in place."""
    path = root / "CHANGELOG.md"
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ReleaseError(f"cannot read CHANGELOG.md: {exc}") from exc
    path.write_text(roll_changelog_text(text, version, release_on), encoding="utf-8")


def bump_version(version: str, root: Path = ROOT) -> None:
    """Bump [project].version with Commitizen without creating a commit or tag."""
    run(
        [
            sys.executable,
            "-m",
            "commitizen",
            "bump",
            version,
            "--version-files-only",
            "--yes",
        ],
        root=root,
    )
    if project_version(root) != version:
        raise ReleaseError(f"Commitizen did not update [project].version to {version}")


def uv_lock_version(root: Path = ROOT) -> str:
    """Read the root StaffLoop package version from uv.lock."""
    data = tomllib.loads((root / "uv.lock").read_text(encoding="utf-8"))
    return next(
        package["version"]
        for package in data["package"]
        if isinstance(package, dict) and package.get("name") == "staffloop"
    )


def update_lock(version: str, root: Path = ROOT) -> None:
    """Refresh uv.lock with the new root package version, without network I/O."""
    uv = shutil.which("uv")
    if uv is None:
        raise ReleaseError("uv executable not found; install uv 0.14.0")
    run([uv, "lock", "--offline"], root=root)
    if uv_lock_version(root) != version:
        raise ReleaseError(f"uv.lock staffloop version does not match {version}")


def prepare(version: str, release_on: str, root: Path = ROOT) -> str:
    """Create the release branch and commit; return the branch name."""
    validate_version(version)
    validate_date(release_on)
    current = project_version(root)
    if version_key(version) <= version_key(current):
        raise ReleaseError(f"{version} must be greater than the current version {current}")
    ensure_release_start(root)
    branch = f"chore/release-{version}"
    git("switch", "-c", branch, root=root)
    bump_version(version, root)
    update_lock(version, root)
    roll_changelog(root, version, release_on)
    git("add", "pyproject.toml", "uv.lock", "CHANGELOG.md", root=root)
    git("commit", "-m", f"chore(release): {version}", root=root)
    return branch


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("version", help="next SemVer product version, for example 0.3.0")
    parser.add_argument(
        "--date",
        default=None,
        help="changelog release date YYYY-MM-DD (default: today in Europe/Chisinau)",
    )
    args = parser.parse_args(argv)
    release_on = args.date or release_date()
    try:
        branch = prepare(args.version, release_on)
    except ReleaseError as exc:
        print(f"release-prep: {exc}", file=sys.stderr)
        return 1
    print(f"release-prep: prepared {args.version} on {branch}")
    print("next: push the branch, open a PR, wait for green CI, merge, then tag")
    print(f"      v{args.version} on the merged main commit")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
