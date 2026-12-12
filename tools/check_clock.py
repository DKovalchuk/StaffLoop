#!/usr/bin/env python3
"""Fail when application code reads the wall clock outside the clock adapters.

Every business date decision goes through ``Clock.now()``. The only allowed places are the
system clock adapter and the virtual clock adapter.
"""

from __future__ import annotations

import argparse
import ast
import sys
from pathlib import Path

ALLOWED = {
    Path("core/clock.py"),
    Path("infrastructure/clock/virtual.py"),
}
WALL_CLOCK = {
    "datetime.now",
    "datetime.datetime.now",
    "datetime.utcnow",
    "datetime.datetime.utcnow",
    "date.today",
    "datetime.date.today",
    "time.time",
}


def dotted(node: ast.expr) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        parent = dotted(node.value)
        return f"{parent}.{node.attr}" if parent else node.attr
    return ""


def is_allowed(path: Path, root: Path) -> bool:
    relative = path.relative_to(root)
    return any(relative == allowed or allowed in relative.parents for allowed in ALLOWED)


def check(path: Path) -> list[str]:
    problems: list[str] = []
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and dotted(node.func) in WALL_CLOCK:
            problems.append(f"{path}:{node.lineno}: wall clock call {dotted(node.func)}")
    return problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--path", default="src/staffloop", help="source root")
    args = parser.parse_args(argv)

    root = Path(args.path)
    if not root.is_dir():
        print(f"clock-guard: path not found: {root}", file=sys.stderr)
        return 2

    problems: list[str] = []
    checked = 0
    for path in sorted(root.rglob("*.py")):
        if "__pycache__" in path.parts or is_allowed(path, root):
            continue
        checked += 1
        problems.extend(check(path))

    if problems:
        for problem in problems:
            print(problem)
        print(f"clock-guard: {len(problems)} violation(s)")
        return 1
    print(f"clock-guard: ok ({checked} files)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
