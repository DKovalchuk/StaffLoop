#!/usr/bin/env python3
"""Validate a release tag before promoting a tested image.

The release workflow runs this tool before it promotes an image or creates a
GitHub Release. A release tag must be annotated, match ``v`` plus the product
version at the tagged commit, point to a commit that is an ancestor of the main
branch, and have a matching dated section in the curated ``CHANGELOG.md``.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SEMVER = (
    r"(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)"
    r"(?:-((?:0|[1-9]\d*|\d*[A-Za-z-][0-9A-Za-z-]*)"
    r"(?:\.(?:0|[1-9]\d*|\d*[A-Za-z-][0-9A-Za-z-]*))*))?"
)
TAG_RE = re.compile(rf"^v({SEMVER})$")


class ReleaseTagError(RuntimeError):
    """Raised when git cannot answer a validation question."""


def _git(*args: str, root: Path = ROOT) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args],
        cwd=root,
        check=False,
        capture_output=True,
        text=True,
    )


def _git_text(*args: str, root: Path = ROOT) -> str:
    result = _git(*args, root=root)
    if result.returncode != 0:
        detail = result.stderr.strip() or result.stdout.strip()
        raise ReleaseTagError(f"git {' '.join(args)} failed: {detail}")
    return result.stdout.strip()


def _tag_commit(tag: str, root: Path = ROOT) -> str | None:
    result = _git("rev-list", "-n", "1", f"refs/tags/{tag}", root=root)
    if result.returncode != 0 or not result.stdout.strip():
        return None
    return result.stdout.strip()


def _changelog_has_section(changelog: str, version: str) -> bool:
    heading = re.compile(rf"^## \[{re.escape(version)}\] - \d{{4}}-\d{{2}}-\d{{2}}$", re.MULTILINE)
    return heading.search(changelog) is not None


def validate_release_tag(
    tag: str,
    main_ref: str = "origin/main",
    root: Path = ROOT,
) -> list[str]:
    """Return all validation errors for a candidate release tag."""
    match = TAG_RE.fullmatch(tag)
    if match is None:
        return [f"tag {tag!r} does not match vMAJOR.MINOR.PATCH[-prerelease]"]
    version = match.group(1)
    errors: list[str] = []

    tag_type = _git("cat-file", "-t", f"refs/tags/{tag}", root=root)
    if tag_type.returncode != 0:
        return [f"tag {tag!r} does not exist"]
    if tag_type.stdout.strip() != "tag":
        errors.append(f"tag {tag!r} is not annotated")

    commit = _tag_commit(tag, root=root)
    if commit is None:
        return [*errors, f"tag {tag!r} does not resolve to a commit"]

    ancestry = _git("merge-base", "--is-ancestor", commit, main_ref, root=root)
    if ancestry.returncode != 0:
        errors.append(f"tag commit {commit} is not an ancestor of {main_ref}")

    project = _git("show", f"{commit}:pyproject.toml", root=root)
    if project.returncode != 0:
        errors.append("tag commit has no pyproject.toml")
    else:
        try:
            package_version = tomllib.loads(project.stdout)["project"]["version"]
        except tomllib.TOMLDecodeError, KeyError, TypeError:
            errors.append("tag commit pyproject.toml has no readable [project].version")
        else:
            if tag != f"v{package_version}":
                errors.append(f"tag {tag!r} does not match [project].version {package_version!r}")

    changelog = _git("show", f"{commit}:CHANGELOG.md", root=root)
    if changelog.returncode != 0:
        errors.append("tag commit has no CHANGELOG.md")
    elif not _changelog_has_section(changelog.stdout, version):
        errors.append(f"CHANGELOG.md has no released section for {version}")

    return errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tag", required=True, help="annotated release tag, for example v0.3.0")
    parser.add_argument("--main-ref", default="origin/main", help="main ref to validate ancestry")
    args = parser.parse_args(argv)
    try:
        errors = validate_release_tag(args.tag, main_ref=args.main_ref)
    except ReleaseTagError as exc:
        print(f"release-tag: {exc}", file=sys.stderr)
        return 1
    if errors:
        for error in errors:
            print(f"release-tag: {error}", file=sys.stderr)
        return 1
    print(f"release-tag: ok ({args.tag})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
