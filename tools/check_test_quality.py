#!/usr/bin/env python3
"""Static checks for the qualitative test contract.

Checks, per test module:

- every test function has a pytest marker (``unit``, ``integration``, ``acceptance``, ...);
- every test function contains an assertion, a Playwright ``expect`` or an expected-error context;
- no ``assert True`` / ``assert 1``;
- no ``time.sleep`` in tests;
- no ``pytest.skip`` call (use ``skipif`` with an environment reason);
- no ``except Exception: pass``.

These checks are cheap and deterministic. They do not replace the test matrix in
``docs/engineering/TEST_QUALITY.md`` or human review.
"""

from __future__ import annotations

import argparse
import ast
import sys
from pathlib import Path

MARKERS = {
    "unit",
    "integration",
    "acceptance",
    "contract",
    "e2e",
    "prod_smoke",
    "fault_injection",
    "security",
    "offline",
    "slow",
    "llm_live",
}
ASSERTION_CALLS = {
    "pytest.raises",
    "pytest.warns",
    "pytest.fail",
    "pytest.xfail",
    # Playwright's auto-waiting assertion API is a real assertion in browser tests.
    "expect",
}


def dotted(node: ast.expr) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        parent = dotted(node.value)
        return f"{parent}.{node.attr}" if parent else node.attr
    return ""


def marker_names(node: ast.AST) -> set[str]:
    """Collect marker names from ``pytest.mark.<name>`` expressions."""
    names: set[str] = set()
    for child in ast.walk(node):
        if (
            isinstance(child, ast.Attribute)
            and isinstance(child.value, ast.Attribute)
            and dotted(child.value).startswith("pytest.mark")
        ):
            names.add(child.attr)
    return names


def file_markers(tree: ast.Module) -> set[str]:
    names: set[str] = set()
    for statement in tree.body:
        if isinstance(statement, ast.Assign):
            for target in statement.targets:
                if isinstance(target, ast.Name) and target.id == "pytestmark":
                    names |= marker_names(statement.value)
        elif isinstance(statement, ast.AnnAssign):
            target = statement.target
            if isinstance(target, ast.Name) and target.id == "pytestmark" and statement.value:
                names |= marker_names(statement.value)
    return names


def function_markers(node: ast.FunctionDef | ast.AsyncFunctionDef) -> set[str]:
    names: set[str] = set()
    for decorator in node.decorator_list:
        names |= marker_names(decorator)
    return names


def has_assertion(node: ast.FunctionDef | ast.AsyncFunctionDef) -> bool:
    for child in ast.walk(node):
        if isinstance(child, ast.Assert):
            return True
        if isinstance(child, ast.Call) and dotted(child.func) in ASSERTION_CALLS:
            return True
    return False


def is_trivial_assert(node: ast.Assert) -> bool:
    test = node.test
    return isinstance(test, ast.Constant) and bool(test.value)


def has_sleep(node: ast.FunctionDef | ast.AsyncFunctionDef) -> bool:
    return any(
        isinstance(child, ast.Call) and dotted(child.func) == "time.sleep"
        for child in ast.walk(node)
    )


def has_skip_call(node: ast.FunctionDef | ast.AsyncFunctionDef) -> bool:
    return any(
        isinstance(child, ast.Call) and dotted(child.func) == "pytest.skip"
        for child in ast.walk(node)
    )


def has_swallowed_exception(node: ast.FunctionDef | ast.AsyncFunctionDef) -> bool:
    for child in ast.walk(node):
        if not isinstance(child, ast.ExceptHandler):
            continue
        if child.type is not None and dotted(child.type) not in {"Exception", "BaseException"}:
            continue
        body = [item for item in child.body if not isinstance(item, ast.Pass)]
        if not body:
            return True
    return False


def check_file(path: Path) -> list[str]:
    problems: list[str] = []
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    shared = file_markers(tree)
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        if not node.name.startswith("test_"):
            continue
        where = f"{path}:{node.lineno}"
        markers = shared | function_markers(node)
        if not markers & MARKERS:
            problems.append(f"{where}: {node.name} has no pytest marker")
        if not has_assertion(node):
            problems.append(f"{where}: {node.name} has no assertion or expected-error check")
        if has_sleep(node):
            problems.append(f"{where}: {node.name} calls time.sleep")
        if has_skip_call(node):
            problems.append(f"{where}: {node.name} calls pytest.skip; use skipif with a reason")
        if has_swallowed_exception(node):
            problems.append(f"{where}: {node.name} swallows a broad exception")
        for child in ast.walk(node):
            if isinstance(child, ast.Assert) and is_trivial_assert(child):
                problems.append(f"{where}: {node.name} asserts a constant")
    return problems


def test_modules(root: Path) -> list[Path]:
    return sorted(path for path in root.rglob("test_*.py") if "__pycache__" not in path.parts)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--path", default="tests", help="directory to scan")
    parser.add_argument("--quiet", action="store_true")
    args = parser.parse_args(argv)

    root = Path(args.path)
    if not root.is_dir():
        print(f"test-quality: path not found: {root}", file=sys.stderr)
        return 2

    modules = test_modules(root)
    problems: list[str] = []
    tests = 0
    for module in modules:
        tree = ast.parse(module.read_text(encoding="utf-8"), filename=str(module))
        tests += sum(
            1
            for node in ast.walk(tree)
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
            and node.name.startswith("test_")
        )
        problems.extend(check_file(module))

    if problems:
        for problem in problems:
            print(problem)
        print(f"test-quality: {len(problems)} violation(s) in {len(modules)} file(s)")
        return 1
    if not args.quiet:
        print(f"test-quality: ok ({tests} tests in {len(modules)} files)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
