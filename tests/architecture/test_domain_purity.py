"""Architecture rules that static import contracts cannot express.

The domain must stay pure and deterministic: no adapter libraries, no filesystem or network,
no wall clock. The check walks the AST instead of importing the modules, so a violation fails
with a file and line.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

DOMAIN = Path(__file__).resolve().parents[2] / "src" / "staffloop" / "domain"

FORBIDDEN_MODULES = {
    "fastapi",
    "httpx",
    "pydantic",
    "requests",
    "sqlalchemy",
    "structlog",
    "babel",
    "docxtpl",
    "os",
    "pathlib",
    "socket",
    "subprocess",
    "urllib",
    "http",
}

WALL_CLOCK_CALLS = {
    "datetime.now",
    "datetime.datetime.now",
    "datetime.utcnow",
    "datetime.datetime.utcnow",
    "date.today",
    "datetime.date.today",
    "time.time",
}


def _dotted(node: ast.expr) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        parent = _dotted(node.value)
        return f"{parent}.{node.attr}" if parent else node.attr
    return ""


def _violations() -> list[str]:
    found: list[str] = []
    for path in sorted(DOMAIN.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    root = alias.name.split(".")[0]
                    if root in FORBIDDEN_MODULES:
                        found.append(f"{path}:{node.lineno}: forbidden import {alias.name}")
            elif isinstance(node, ast.ImportFrom) and node.module:
                root = node.module.split(".")[0]
                if root in FORBIDDEN_MODULES:
                    found.append(f"{path}:{node.lineno}: forbidden import {node.module}")
                if root == "staffloop" and not node.module.startswith("staffloop.domain"):
                    found.append(f"{path}:{node.lineno}: domain imports {node.module}")
            elif isinstance(node, ast.Call):
                name = _dotted(node.func)
                if name in WALL_CLOCK_CALLS:
                    found.append(f"{path}:{node.lineno}: wall clock call {name}")
    return found


def test_domain_is_pure_and_deterministic() -> None:
    problems = _violations()
    assert not problems, "domain purity violations:\n" + "\n".join(problems)
