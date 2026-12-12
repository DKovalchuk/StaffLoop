#!/usr/bin/env python3
"""Generate a scaled checkpoint checklist from the current change.

The tool classifies the diff into engineering areas, chooses depth L0-L3, and prints the
criteria, questions, and commands required by ``docs/engineering/CHECKPOINTS.md``.

It is advisory: the analysis and the decisions stay with the agent and the reviewer.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

LEVELS = ("L0", "L1", "L2", "L3")
LEVEL_LABEL = {
    "L0": "quick",
    "L1": "standard",
    "L2": "deep",
    "L3": "critical",
}

AREA_PATTERNS: dict[str, tuple[str, ...]] = {
    "identity": (
        "/auth",
        "auth_",
        "session",
        "password",
        "rbac",
        "permission",
        "delegation",
        "identity",
        "roles",
        "users",
    ),
    "data": ("migrations/", "spec/11", "alembic"),
    "persistence": ("infrastructure/db/", "mapper", "repository", "models"),
    "policy": ("policy", "eligibility", "balance", "accrual", "coverage", "absence", "leave"),
    "money": ("money", "payroll", "compensation", "salary"),
    "external": ("llm", "outbox", "dispatcher", "http", "provider", "notification"),
    "observability": ("log", "metric", "health", "audit", "telemetry", "trace"),
    "api": ("interfaces/api", "routes", "openapi"),
    "ui": ("interfaces/web", "templates", "static"),
    "i18n": ("i18n", "glossary", "locales", "config/i18n"),
    "ci": (
        ".github/workflows",
        "dockerfile",
        "compose",
        "makefile",
        "pyproject.toml",
        "uv.lock",
        "alembic.ini",
    ),
    "domain": ("src/staffloop/domain",),
    "application": ("src/staffloop/application",),
    "infrastructure": ("src/staffloop/infrastructure",),
    "config": ("config/",),
    "tooling": ("tools/", "scripts/"),
    "tests": ("tests/",),
    "docs": ("docs/", "readme", "agents.md"),
    "spec": ("spec/",),
}

HIGH = {"identity", "data", "policy", "money", "external", "ci"}
MEDIUM = {
    "observability",
    "api",
    "ui",
    "i18n",
    "domain",
    "application",
    "infrastructure",
    "config",
    "spec",
}


@dataclass(frozen=True)
class Change:
    """One changed file and its line counts."""

    path: str
    added: int = 0
    deleted: int = 0

    @property
    def loc(self) -> int:
        return self.added + self.deleted


@dataclass(frozen=True)
class Assessment:
    """Risk assessment for a checkpoint."""

    scope: str
    level: str
    score: int
    loc: int
    files: int
    areas: dict[str, tuple[str, ...]]
    reasons: tuple[str, ...] = field(default_factory=tuple)


def file_areas(path: str) -> set[str]:
    """Return the areas one path touches, without keyword noise from docs/spec paths."""
    lower = path.lower()
    if lower.startswith("tests/"):
        return {"tests"}
    if lower.startswith("docs/"):
        return {"docs"}
    if lower.startswith("spec/"):
        return {"spec", "data"} if "11_data_model" in lower else {"spec"}
    return {
        area
        for area, needles in AREA_PATTERNS.items()
        if any(needle in lower for needle in needles)
    }


def is_non_runtime(path: str) -> bool:
    """True for tests and human docs; their paths do not raise the risk level."""
    lower = path.lower()
    if lower.startswith("spec/"):
        return False
    return (
        lower.startswith("tests/")
        or lower.startswith("docs/")
        or lower.endswith(".md")
        or lower in {"readme", "readme.md", "agents.md"}
    )


def classify(files: list[Change]) -> dict[str, tuple[str, ...]]:
    """Map each changed file to the areas it touches."""
    areas: dict[str, list[str]] = {}
    for change in files:
        for area in file_areas(change.path):
            areas.setdefault(area, []).append(change.path)
    return {area: tuple(paths) for area, paths in sorted(areas.items())}


def assess(files: list[Change], *, scope: str = "task") -> Assessment:
    """Compute the checkpoint level from areas, size, and scope."""
    areas = classify(files)
    loc = sum(change.loc for change in files)
    code_areas: set[str] = set()
    code_changes = [change for change in files if not is_non_runtime(change.path)]
    for change in code_changes:
        code_areas |= file_areas(change.path)
    code_loc = sum(change.loc for change in code_changes)
    score = 3 if code_areas & HIGH else 2 if code_areas & MEDIUM else 1
    reasons: list[str] = []

    if code_areas & HIGH:
        reasons.append("high-impact area: " + ", ".join(sorted(code_areas & HIGH)))
        score = max(score, 4)
    if "data" in areas:
        score += 1
        reasons.append("schema/migration change")
    large = code_loc > 400 or len(code_changes) > 20
    if large:
        score += 2
        reasons.append(f"large change: {code_loc} code lines, {len(code_changes)} code files")
    if large and code_areas & {"identity", "data", "policy", "money", "external"}:
        score += 1
        reasons.append("large change in a high-impact area")
    if scope == "feature":
        score += 2
        reasons.append("feature checkpoint")
    elif scope == "release":
        score += 4
        reasons.append("release checkpoint")
    if not code_areas:
        score -= 2
        reasons.append("docs/tests only")

    if scope == "release" or score >= 7:
        level = "L3"
    elif score >= 4:
        level = "L2"
    elif score >= 2:
        level = "L1"
    else:
        level = "L0"

    return Assessment(
        scope=scope,
        level=level,
        score=score,
        loc=loc,
        files=len(files),
        areas=areas,
        reasons=tuple(reasons),
    )


CRITERIA: tuple[dict[str, object], ...] = (
    {
        "id": "spec",
        "level": "L0",
        "title": "Spec and acceptance",
        "questions": (
            "Does the diff match the AC and the feature, with no silent drift?",
            "Are statuses, names, routes, roles, and legal values unchanged or patched?",
        ),
        "evidence": "AC ids, feature scenarios, spec diff, changelog",
    },
    {
        "id": "correctness",
        "level": "L1",
        "title": "Correctness and edge cases",
        "questions": (
            "Do happy, negative, and boundary paths behave correctly?",
            "Are state transitions, idempotency, and error contracts right?",
        ),
        "evidence": "test matrix, failing-before/green-after",
    },
    {
        "id": "tests",
        "level": "L1",
        "title": "Test quality and coverage",
        "questions": (
            "Would a test fail if the behaviour regressed?",
            "Are the matrix cells filled and the gates green?",
        ),
        "evidence": "make verify, coverage, mutation (L3)",
    },
    {
        "id": "architecture",
        "level": "L1",
        "title": "Architecture and boundaries",
        "questions": (
            "Dependency rule, aggregate invariants, ports/adapters, no business logic in DB/router?",
            "Is there an abstraction without a witness?",
        ),
        "evidence": "lint-imports, architecture tests, diff review",
    },
    {
        "id": "security",
        "level": "L1",
        "title": "Security and privacy",
        "questions": (
            "Authn/authz server-side, secrets/PII, injection, CSRF, uploads, supply chain?",
            "Do denial paths have tests?",
        ),
        "evidence": "bash: make security; gitleaks; denial tests",
    },
    {
        "id": "ops_docs",
        "level": "L1",
        "title": "Operations and documentation",
        "questions": (
            "Changelog, runbook/config, rollback, ADR/decision record?",
            "Can the next agent run and undo this?",
        ),
        "evidence": "docs diff, changelog, rollback statement",
    },
    {
        "id": "data",
        "level": "L2",
        "title": "Data and migrations",
        "questions": (
            "Single head, upgrade/backfill/downgrade, constraints, indexes, lock timeout?",
            "Did the query plan improve or regress?",
        ),
        "evidence": "bash: alembic heads; pytest -m integration; EXPLAIN",
    },
    {
        "id": "reliability",
        "level": "L2",
        "title": "Reliability",
        "questions": (
            "Idempotency, retry classification, timeout, circuit breaker, optimistic lock, outbox?",
            "What happens on a duplicate, timeout, or partial failure?",
        ),
        "evidence": "fault-injection tests, retry/timeout config",
    },
    {
        "id": "observability",
        "level": "L2",
        "title": "Observability",
        "questions": (
            "Logs/metrics/health/audit fields present, no PII?",
            "Can an operator see the failure and correlate it?",
        ),
        "evidence": "log fields, metrics, health, audit test",
    },
    {
        "id": "performance",
        "level": "L2",
        "title": "Performance",
        "questions": (
            "N+1, index use, payload size, p95 budget on seeded data?",
            "Is a new index justified by a query, not a guess?",
        ),
        "evidence": "EXPLAIN on seed, timing before/after",
    },
    {
        "id": "i18n",
        "level": "L2",
        "title": "i18n and accessibility",
        "questions": (
            "ru/ro/en resolve, fallback, plurals 1/2/5/19/20/101, glossary, labels?",
            "Are UI states accessible and translated?",
        ),
        "evidence": "bash: make i18n; locale tests",
    },
    {
        "id": "adversarial",
        "level": "L3",
        "title": "Adversarial and fault injection",
        "questions": (
            "What if the dependency is down, the clock jumps, the payload is hostile, the DB is slow?",
            "Which invariant can an attacker or a bug break?",
        ),
        "evidence": "fault-injection tests, offline path, rollback drill",
    },
    {
        "id": "release",
        "level": "L3",
        "title": "Release and rollback",
        "questions": (
            "Does the prod harness migrate, seed, smoke, backup/restore?",
            "Is the rollback tested and the image/digest/SBOM recorded?",
        ),
        "evidence": "make verify-full; make prod-*; rollback drill",
    },
)


def criteria_for(level: str) -> list[dict[str, object]]:
    """Return the criteria required at a level."""
    allowed = set(LEVELS[: LEVELS.index(level) + 1])
    return [item for item in CRITERIA if item["level"] in allowed]


def commands_for(assessment: Assessment) -> list[str]:
    """Return the commands and evidence hints for the level/areas."""
    commands = ["make verify", "uv run python tools/check_test_quality.py"]
    if assessment.level in {"L2", "L3"}:
        commands += [
            "uv run pytest -m integration -q",
            "make security",
            "uv run alembic heads",
        ]
    if "data" in assessment.areas:
        commands.append("EXPLAIN (ANALYZE, BUFFERS) on the seeded query")
    if "i18n" in assessment.areas or "ui" in assessment.areas:
        commands.append("make i18n")
    if "performance" in assessment.areas or assessment.level == "L3":
        commands.append("record p95 / EXPLAIN before and after")
    if assessment.scope in {"feature", "release"}:
        commands += ["make test-e2e", "make verify-full"]
    if assessment.scope == "release":
        commands += ["make prod-up", "make prod-smoke", "make prod-backup", "rollback drill"]
    return commands


def render_markdown(assessment: Assessment) -> str:
    """Render the checkpoint checklist."""
    lines = [
        "# Checkpoint",
        "",
        f"- Scope: **{assessment.scope}**",
        f"- Depth: **{assessment.level} ({LEVEL_LABEL[assessment.level]})**, score {assessment.score}",
        f"- Change: {assessment.files} files, {assessment.loc} changed lines",
        "- Areas: " + (", ".join(assessment.areas) if assessment.areas else "none"),
    ]
    if assessment.reasons:
        lines.append("- Why: " + "; ".join(assessment.reasons))
    lines += ["", "## Required criteria", ""]
    for index, criterion in enumerate(criteria_for(assessment.level), start=1):
        lines.append(f"### {index}. {criterion['title']} ({criterion['level']})")
        for question in criterion["questions"]:  # type: ignore[index]
            lines.append(f"- {question}")
        lines.append(f"- Evidence: {criterion['evidence']}")
        lines.append("")
    lines += ["## Gates", "", "```bash"]
    lines += commands_for(assessment)
    lines += ["```", ""]
    lines += [
        "## Findings and decisions",
        "",
        "| Severity | Finding | Action | Owner | Due |",
        "|---|---|---|---|---|",
        "|  |  |  |  |  |",
        "",
        "Severity: blocker / major / minor / decision needed. A blocker is fixed before merge;",
        "a major without an owner and date is unresolved.",
        "",
        "## Evidence",
        "",
        "- [ ] Commands and results recorded",
        "- [ ] Test matrix filled (happy / negative / boundary / side effects)",
        "- [ ] Coverage numbers: domain ___%, overall ___%, changed ___%",
        "- [ ] Security/PII confirmation",
        "- [ ] Migration/index evidence (if data changed)",
        "- [ ] Rollback statement",
        "",
    ]
    return "\n".join(lines)


def git_changes(base: str) -> list[Change]:
    """Collect tracked and untracked changes against a base ref."""
    diff = subprocess.run(
        ["git", "diff", "--numstat", base],
        capture_output=True,
        text=True,
        check=False,
    )
    if diff.returncode != 0:
        raise SystemExit(f"git diff failed: {diff.stderr.strip()}")
    changes: list[Change] = []
    for line in diff.stdout.splitlines():
        parts = line.split("\t")
        if len(parts) != 3:
            continue
        added, deleted, path = parts
        changes.append(
            Change(
                path=path,
                added=0 if added == "-" else int(added),
                deleted=0 if deleted == "-" else int(deleted),
            )
        )
    untracked = subprocess.run(
        ["git", "ls-files", "--others", "--exclude-standard"],
        capture_output=True,
        text=True,
        check=False,
    )
    for path in untracked.stdout.splitlines():
        changes.append(Change(path=path))
    return changes


def parse_files(value: str) -> list[Change]:
    """Parse a comma-separated file list for tests and manual runs."""
    return [Change(path=item.strip()) for item in value.split(",") if item.strip()]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", default=os.getenv("CHECKPOINT_BASE", "origin/main"))
    parser.add_argument("--scope", choices=["task", "feature", "release"], default="task")
    parser.add_argument("--files", default="", help="comma-separated paths; skips git")
    parser.add_argument("--format", choices=["md", "json"], default="md")
    parser.add_argument("--out", default="")
    parser.add_argument("--quiet", action="store_true")
    args = parser.parse_args(argv)

    try:
        changes = parse_files(args.files) if args.files else git_changes(args.base)
    except SystemExit as error:
        print(error, file=sys.stderr)
        return 2

    assessment = assess(changes, scope=args.scope)
    if args.format == "json":
        payload = {
            "scope": assessment.scope,
            "level": assessment.level,
            "score": assessment.score,
            "files": assessment.files,
            "loc": assessment.loc,
            "areas": assessment.areas,
            "reasons": assessment.reasons,
            "criteria": criteria_for(assessment.level),
            "commands": commands_for(assessment),
        }
        output = json.dumps(payload, indent=2)
    else:
        output = render_markdown(assessment)

    if args.out:
        Path(args.out).write_text(output + "\n", encoding="utf-8")
        if not args.quiet:
            print(f"checkpoint: {assessment.level} -> {args.out}")
    elif not args.quiet:
        print(output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
