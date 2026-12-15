#!/usr/bin/env python3
"""StaffLoop specification linter (Phase 0 package, Phase 1 implementation).

Checks that the specification package is complete, parseable, and internally consistent.
It runs alongside Phase 1 code and validates the specs, not the runtime.

Usage:
    python3 tools/spec_lint.py [--strict]

Exit code 0 when there are no errors; 1 otherwise. Warnings are printed but do not fail
unless --strict is passed.
"""

from __future__ import annotations

import re
import sys
from collections.abc import Iterable
from pathlib import Path
from typing import Any

try:
    import yaml
except ImportError:  # pragma: no cover - developer feedback
    print("PyYAML is required: python3 -m pip install pyyaml", file=sys.stderr)
    raise SystemExit(2) from None

ROOT = Path(__file__).resolve().parent.parent
STRICT = "--strict" in sys.argv[1:]

errors: list[str] = []
warnings: list[str] = []


def err(message: str) -> None:
    errors.append(message)


def warn(message: str) -> None:
    warnings.append(message)


def path(relative: str) -> Path:
    return ROOT / relative


def read(relative: str) -> str:
    p = path(relative)
    try:
        return p.read_text(encoding="utf-8")
    except OSError as exc:
        err(f"cannot read {relative}: {exc}")
        return ""


def load_yaml(relative: str) -> Any:
    p = path(relative)
    if not p.exists():
        err(f"missing YAML file: {relative}")
        return None
    try:
        return yaml.safe_load(p.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        err(f"{relative}: YAML parse error: {exc}")
        return None
    except OSError as exc:
        err(f"{relative}: cannot read: {exc}")
        return None


def require_files() -> None:
    required = [
        ".gitignore",
        "AGENTS.md",
        "CONTRIBUTING.md",
        "SECURITY.md",
        "CODEOWNERS",
        "LICENSE_STATUS.md",
        "README.md",
        "README.ru.md",
        ".github/PULL_REQUEST_TEMPLATE.md",
        ".github/ISSUE_TEMPLATE/bug.yml",
        ".github/ISSUE_TEMPLATE/feature.yml",
        ".github/ISSUE_TEMPLATE/task.yml",
        "docs/PROJECT.md",
        "docs/DECISIONS.md",
        "docs/ROADMAP.md",
        "docs/legal/md-labor-code-notes.md",
        "docs/legal/sources.md",
        "docs/legal/IP.md",
        "docs/engineering/RULES.md",
        "docs/engineering/DDD.md",
        "docs/engineering/SPEC_FLOW.md",
        "docs/engineering/TESTING.md",
        "docs/engineering/VERSIONING.md",
        "docs/engineering/BRANCHING.md",
        "docs/engineering/CI_CD.md",
        "docs/engineering/RELIABILITY.md",
        "docs/engineering/OBSERVABILITY.md",
        "docs/engineering/PROD_HARNESS.md",
        "SPEC/00_INDEX.md",
        "SPEC/01_PRD.yaml",
        "SPEC/02_DOMAIN.yaml",
        "SPEC/03_POLICIES.yaml",
        "SPEC/04_API.yaml",
        "SPEC/05_UI.md",
        "SPEC/06_SEED.yaml",
        "SPEC/07_I18N.yaml",
        "SPEC/08_NFR.yaml",
        "SPEC/09_TASKS.yaml",
        "SPEC/10_ACCEPTANCE.md",
        "SPEC/11_DATA_MODEL.sql",
        "SPEC/12_AGENT_TOOLS.yaml",
        "SPEC/13_RBAC_MATRIX.md",
        "SPEC/14_AVAILABILITY.md",
        "SPEC/15_POLICY_ENGINE.md",
        "SPEC/16_DOCUMENTS.md",
        "SPEC/17_DEMO_SCRIPT.md",
        "SPEC/18_TEST_PLAN.md",
        "SPEC/19_DELIVERY_SECURITY.md",
        "SPEC/20_TRACING.md",
        "config/calendars/md-2026.yaml",
        "config/policies/leave_approval_v1.yaml",
        "config/i18n/glossary.yaml",
        "tools/spec_lint.py",
    ]
    required += [
        f"docs/adr/{n:04d}-" + name
        for n, name in [
            (1, "python-fastapi-postgres.md"),
            (2, "server-rendered-htmx.md"),
            (3, "policy-as-data-trace.md"),
            (4, "virtual-clock-offline-demo.md"),
            (5, "documents-first-docx.md"),
            (6, "private-repo-license-deferred.md"),
            (7, "i18n-json-babel.md"),
            (8, "ddd-lite-modular-monolith.md"),
            (9, "spec-first-pytest-bdd.md"),
            (10, "quality-ci-reliability-observability.md"),
        ]
    ]
    for relative in required:
        if not path(relative).exists():
            err(f"missing required file: {relative}")


def check_yaml_everywhere() -> None:
    skip_parts = {
        ".git",
        "node_modules",
        ".venv",
        ".pre-commit",
        ".uv-cache",
        ".uv-python",
        ".docker",
        ".playwright",
        "_work",
        "chat-export",
    }
    for p in ROOT.rglob("*.y*ml"):
        if any(part in skip_parts for part in p.parts):
            continue
        try:
            yaml.safe_load(p.read_text(encoding="utf-8"))
        except yaml.YAMLError as exc:
            err(f"{p.relative_to(ROOT)}: YAML parse error: {exc}")


def check_acceptance_and_features() -> None:
    acceptance = read("SPEC/10_ACCEPTANCE.md")
    found = set(re.findall(r"AC-\d{2}", acceptance))
    expected = {f"AC-{i:02d}" for i in range(1, 17)}
    for ac in sorted(expected - found):
        err(f"SPEC/10_ACCEPTANCE.md: missing {ac}")
    for ac in sorted(found - expected):
        warn(f"SPEC/10_ACCEPTANCE.md: unexpected {ac}")

    features_dir = path("specs/features")
    if not features_dir.exists():
        err("missing specs/features directory")
        return
    features = sorted(features_dir.glob("*.feature"))
    if not features:
        err("specs/features: no .feature files")
        return
    for ac in sorted(expected):
        matches = [p for p in features if p.name.startswith(ac)]
        if not matches:
            err(f"specs/features: no feature file starting with {ac}")
            continue
        text = "\n".join(p.read_text(encoding="utf-8") for p in matches)
        if not re.search(r"^\s*Feature:", text, re.MULTILINE):
            err(f"specs/features: {ac} feature has no Feature: line")
        if not re.search(r"^\s*Scenario(?: Outline)?:", text, re.MULTILINE):
            err(f"specs/features: {ac} feature has no Scenario")
    for feature in features:
        text = feature.read_text(encoding="utf-8")
        if re.search(r"\bTODO\b|\bFIXME\b", text):
            warn(f"specs/features/{feature.name}: contains TODO/FIXME")
        if not re.search(r"^\s*(Given|When|Then)\b", text, re.MULTILINE):
            warn(f"specs/features/{feature.name}: no Given/When/Then step")


def check_tasks() -> dict[str, Any]:
    doc = load_yaml("SPEC/09_TASKS.yaml")
    if not isinstance(doc, dict):
        return {}
    tasks = doc.get("tasks")
    if not isinstance(tasks, list) or not tasks:
        err("SPEC/09_TASKS.yaml: tasks must be a non-empty list")
        return {}
    by_id: dict[str, dict[str, Any]] = {}
    for task in tasks:
        if not isinstance(task, dict) or "id" not in task:
            err("SPEC/09_TASKS.yaml: task without id")
            continue
        task_id = str(task["id"])
        if task_id in by_id:
            err(f"SPEC/09_TASKS.yaml: duplicate task id {task_id}")
        by_id[task_id] = task
    # Phase 1 backlog T01-T26 (T17-T19 are the T08 follow-ups; T20-T22 are the T11
    # follow-ups that need T09/T10 and the final agent-tool evidence; T23-T25 are the
    # cross-project correlation/tracing rollout; T26 is the time-boxed Azure demo;
    # T14a is the lead-approved T14 slice).
    expected = {f"T{i:02d}" for i in range(1, 27)} | {"T14a"}
    for missing in sorted(expected - set(by_id)):
        err(f"SPEC/09_TASKS.yaml: missing {missing}")
    for extra in sorted(set(by_id) - expected):
        warn(f"SPEC/09_TASKS.yaml: unexpected task {extra}")

    acceptance = set(re.findall(r"AC-\d{2}", read("SPEC/10_ACCEPTANCE.md")))
    mentioned: set[str] = set()
    for task_id, task in by_id.items():
        deps = task.get("depends_on") or []
        if not isinstance(deps, list):
            err(f"{task_id}: depends_on must be a list")
            deps = []
        for dep in deps:
            if dep not in by_id:
                err(f"{task_id}: unknown dependency {dep}")
        acs = task.get("ac") or []
        if not isinstance(acs, list):
            err(f"{task_id}: ac must be a list")
            acs = []
        for ac in acs:
            mentioned.add(str(ac))
            if ac not in acceptance:
                err(f"{task_id}: unknown acceptance id {ac}")
        dod = task.get("dod")
        if not isinstance(dod, list) or not dod:
            err(f"{task_id}: dod must be a non-empty list")
        if "estimate_h" not in task:
            warn(f"{task_id}: missing estimate_h")

    for ac in sorted(acceptance - mentioned):
        # T14 is the integration task and may cover everything; still require an explicit
        # mention somewhere for traceability.
        err(f"SPEC/09_TASKS.yaml: {ac} is not referenced by any task")

    # cycle detection
    visiting: set[str] = set()
    visited: set[str] = set()

    def walk(node: str) -> None:
        if node in visiting:
            err(f"SPEC/09_TASKS.yaml: dependency cycle at {node}")
            return
        if node in visited or node not in by_id:
            return
        visiting.add(node)
        for dep in by_id[node].get("depends_on") or []:
            walk(str(dep))
        visiting.remove(node)
        visited.add(node)

    for task_id in by_id:
        walk(task_id)
    return doc


TABLES = {
    "organizations",
    "org_units",
    "positions",
    "people",
    "users",
    "employees",
    "employment_contracts",
    "work_schedules",
    "holiday_calendars",
    "absence_types",
    "leave_balances",
    "accrual_rules",
    "coverage_requirements",
    "blackout_periods",
    "approval_policies",
    "policy_rules",
    "delegation_rules",
    "notice_rules",
    "compensation_rules",
    "requests",
    "approvals",
    "absences",
    "decision_traces",
    "requisitions",
    "candidates",
    "interviews",
    "scorecards",
    "offers",
    "offboarding_cases",
    "lifecycle_tasks",
    "documents",
    "document_templates",
    "notifications",
    "events",
    "audit_logs",
    "payroll_export_rows",
    "agent_tokens",
    "demo_state",
    "idempotency_keys",
    "outbox_events",
    "dead_letter_events",
    "locales",
    "auth_providers",
    "reference_namespaces",
    "reference_labels",
    "auth_identities",
    "local_credentials",
    "user_sessions",
    "permissions",
    "roles",
    "role_permissions",
    "user_role_assignments",
    "delegation_scopes",
    "delegation_reasons",
    "document_families",
    "document_order_types",
    "export_kinds",
    "pay_codes",
    "agent_confirm_tokens",
    "export_tokens",
}


def check_tables() -> None:
    sql = read("SPEC/11_DATA_MODEL.sql")
    if not sql:
        return
    found = {
        name.lower()
        for name in re.findall(
            r"CREATE\s+TABLE(?:\s+IF\s+NOT\s+EXISTS)?\s+([A-Za-z_][A-Za-z0-9_]*)",
            sql,
            re.IGNORECASE,
        )
    }
    for table in sorted(TABLES - found):
        err(f"SPEC/11_DATA_MODEL.sql: missing table {table}")
    for table in sorted(found - TABLES):
        warn(f"SPEC/11_DATA_MODEL.sql: unexpected table {table}")
    if "PRIMARY KEY" not in sql.upper():
        err("SPEC/11_DATA_MODEL.sql: no PRIMARY KEY found")
    if "REFERENCES" not in sql.upper():
        warn("SPEC/11_DATA_MODEL.sql: no foreign keys found")
    if "idempotency_keys" in found and "key" not in sql.lower():
        warn("SPEC/11_DATA_MODEL.sql: idempotency_keys exists but no key column detected")


METHODS = ("get", "post", "put", "patch", "delete")


def normalize_route(route: str) -> str:
    route = route.strip().rstrip(".,;:)")
    if route.startswith("/api/v1"):
        route = route[len("/api/v1") :] or "/"
    if route != "/":
        route = route.rstrip("/")
    return route


def check_routes() -> None:
    doc = load_yaml("SPEC/04_API.yaml")
    if not isinstance(doc, dict):
        return
    paths = doc.get("paths")
    if not isinstance(paths, dict):
        err("SPEC/04_API.yaml: no OpenAPI paths mapping")
        return
    found: set[tuple[str, str]] = set()
    for raw_path, item in paths.items():
        if not isinstance(raw_path, str) or not isinstance(item, dict):
            continue
        route = normalize_route(raw_path)
        for method in METHODS:
            if method in item:
                found.add((method.upper(), route))
                if not isinstance(item[method], dict):
                    warn(f"SPEC/04_API.yaml: {method.upper()} {route} has no operation object")

    required: set[tuple[str, str]] = {
        ("POST", "/auth/login"),
        ("POST", "/auth/logout"),
        ("GET", "/me"),
        ("GET", "/me/requests"),
        ("POST", "/me/requests"),
        ("POST", "/me/sick"),
        ("POST", "/me/resignation"),
        ("GET", "/me/calendar"),
        ("GET", "/manager/inbox"),
        ("POST", "/manager/requests/{id}/decide"),
        ("GET", "/manager/team-calendar"),
        ("GET", "/director/exceptions"),
        ("POST", "/director/batch-sign"),
        ("GET", "/admin/policies"),
        ("PUT", "/admin/policies"),
        ("GET", "/hr/requisitions"),
        ("POST", "/hr/requisitions"),
        ("GET", "/hr/candidates"),
        ("POST", "/hr/candidates"),
        ("POST", "/hr/candidates/{id}/parse-cv"),
        ("POST", "/hr/interviews"),
        ("POST", "/hr/scorecards"),
        ("POST", "/hr/offers"),
        ("POST", "/offers/{token}/accept"),
        ("GET", "/hr/offboarding"),
        ("POST", "/hr/offboarding/{id}/tasks/{task}/complete"),
        ("GET", "/calendar/company"),
        ("GET", "/exports/pontaj"),
        ("GET", "/exports/borderou"),
        ("GET", "/documents/{id}"),
        ("GET", "/employees/{id}/dossier"),
        ("GET", "/requests/{id}/trace"),
        ("GET", "/admin/audit/verify"),
        ("POST", "/agent/tools/{tool}"),
        ("GET", "/admin/agent-tokens"),
        ("POST", "/admin/agent-tokens"),
        ("POST", "/admin/agent-tokens/{id}/revoke"),
        ("POST", "/me/requests/assist"),
        ("POST", "/demo/reset"),
        ("POST", "/demo/clock"),
        ("POST", "/demo/toggle-user/{id}"),
        ("GET", "/demo/ledger"),
        ("GET", "/healthz"),
        ("GET", "/readyz"),
        ("GET", "/metrics"),
        ("GET", "/version"),
    }
    for method, route in sorted(required - found, key=lambda x: (x[1], x[0])):
        err(f"SPEC/04_API.yaml: missing route {method} {route}")
    duplicates = {
        (method, route)
        for method, route in found
        if sum(1 for m, r in found if (m, r) == (method, route)) > 1
    }
    if duplicates:
        warn(f"SPEC/04_API.yaml: duplicate routes detected: {sorted(duplicates)}")


MUTATING_TOOLS = {
    "propose_leave",
    "decide_request",
    "report_sick",
    "schedule_interview",
    "submit_scorecard",
    "make_offer",
    "accept_offer",
    "initiate_resignation",
    "complete_task",
}
READONLY_TOOLS = {
    "check_availability",
    "get_balance",
    "list_requests",
    "suggest_alternatives",
    "get_offboarding_status",
    "export_payroll",
}


def walk_dicts(value: Any) -> Iterable[dict[str, Any]]:
    if isinstance(value, dict):
        yield value
        for child in value.values():
            yield from walk_dicts(child)
    elif isinstance(value, list):
        for child in value:
            yield from walk_dicts(child)


def check_agent_tools() -> None:
    doc = load_yaml("SPEC/12_AGENT_TOOLS.yaml")
    if doc is None:
        return
    tools: dict[str, dict[str, Any]] = {}
    for candidate in walk_dicts(doc):
        name = candidate.get("name")
        if isinstance(name, str) and (name in MUTATING_TOOLS or name in READONLY_TOOLS):
            tools.setdefault(name, candidate)
    for name in sorted(MUTATING_TOOLS - set(tools)):
        err(f"SPEC/12_AGENT_TOOLS.yaml: missing mutating tool {name}")
    for name in sorted(READONLY_TOOLS - set(tools)):
        err(f"SPEC/12_AGENT_TOOLS.yaml: missing read-only tool {name}")
    for name, tool in tools.items():
        expected_twophase = name in MUTATING_TOOLS
        actual = tool.get("two_phase")
        if actual is not expected_twophase:
            err(f"SPEC/12_AGENT_TOOLS.yaml: {name} two_phase should be {expected_twophase}")
        scopes = tool.get("required_scopes", tool.get("scopes"))
        if not scopes:
            err(f"SPEC/12_AGENT_TOOLS.yaml: {name} has no required_scopes/scopes")
        elif isinstance(scopes, dict) and not any(scopes.values()):
            err(f"SPEC/12_AGENT_TOOLS.yaml: {name} has an empty scope constraint")
        has_schema = any(
            key in tool
            for key in ("input_schema", "input", "output_schema", "output", "parameters")
        )
        if not has_schema:
            warn(f"SPEC/12_AGENT_TOOLS.yaml: {name} has no input/output schema")


def check_rbac() -> None:
    text = read("SPEC/13_RBAC_MATRIX.md")
    if not text:
        return
    lower = text.lower()
    for role in ("employee", "manager", "director", "hr", "accountant", "owner"):
        if role not in lower:
            err(f"SPEC/13_RBAC_MATRIX.md: role {role} is not covered")
    for phrase in ("self-approval", "delegation", "fallback"):
        if phrase not in lower:
            warn(f"SPEC/13_RBAC_MATRIX.md: missing '{phrase}' discussion")
    if "sod" not in lower and "separation of duties" not in lower:
        warn("SPEC/13_RBAC_MATRIX.md: no SoD statement detected")


def check_glossary() -> None:
    doc = load_yaml("config/i18n/glossary.yaml")
    if doc is None:
        return
    terms: Any
    if isinstance(doc, list):
        terms = doc
    elif isinstance(doc, dict):
        glossary = doc.get("glossary")
        if isinstance(glossary, dict):
            terms = glossary.get("terms")
        else:
            terms = doc.get("terms") or doc.get("entries")
    else:
        terms = None
    if not isinstance(terms, list):
        err("config/i18n/glossary.yaml: expected a list of terms")
        return
    seen: set[str] = set()
    for item in terms:
        if not isinstance(item, dict):
            err("config/i18n/glossary.yaml: term must be a mapping")
            continue
        key = item.get("key") or item.get("id")
        if not key:
            err("config/i18n/glossary.yaml: term without key/id")
        elif key in seen:
            err(f"config/i18n/glossary.yaml: duplicate key {key}")
        else:
            seen.add(key)
        for locale in ("ru", "ro", "en"):
            if not item.get(locale):
                err(f"config/i18n/glossary.yaml: {key} missing {locale}")
    if len(terms) < 30:
        err(f"config/i18n/glossary.yaml: expected >= 30 terms, found {len(terms)}")


def check_i18n() -> None:
    text = read("SPEC/07_I18N.yaml")
    if not text:
        return
    for needle in ("ru", "ro", "en", "fallback", "plural"):
        if needle not in text.lower():
            warn(f"SPEC/07_I18N.yaml: missing '{needle}'")
    for value in ("1", "2", "5", "19", "20", "101"):
        if value not in text:
            warn(f"SPEC/07_I18N.yaml: plural test value {value} missing")


def check_legal() -> None:
    notes = read("docs/legal/md-labor-code-notes.md")
    if notes:
        for article in ("60", "63", "85", "111", "113", "115", "119", "120", "124", "126"):
            if not re.search(rf"\b(?:art\.?|article)\s*{article}\b", notes, re.IGNORECASE):
                warn(f"docs/legal/md-labor-code-notes.md: no reference to art. {article}")
    sources = read("docs/legal/sources.md")
    for needle in ("e-lex.md", "cnas.gov.md"):
        if needle not in sources:
            warn(f"docs/legal/sources.md: source {needle} not found")
    policies = read("SPEC/03_POLICIES.yaml")
    if ("verify: true" in policies or "verify: True" in policies) and not re.search(
        r"(e-lex\.md|legis\.md|source:)", policies, re.IGNORECASE
    ):
        warn("SPEC/03_POLICIES.yaml: verify flags without a visible source")


def check_gitignore() -> None:
    text = read(".gitignore")
    for needle in (".env", "var/", "docs/chat-export/", "docs/_work/"):
        if needle not in text:
            err(f".gitignore: missing {needle}")


def check_engineering_docs() -> None:
    expectations = {
        "docs/engineering/CI_CD.md": ["CodeQL", "gitleaks", "trivy", "GHCR"],
        "docs/engineering/RELIABILITY.md": ["idempotency", "retry", "circuit", "outbox"],
        "docs/engineering/OBSERVABILITY.md": ["/metrics", "/healthz", "/readyz"],
        "docs/engineering/PROD_HARNESS.md": ["compose.prod", "backup", "smoke"],
        "docs/engineering/TESTING.md": ["90", "80", "85", "branch"],
        "docs/engineering/BRANCHING.md": ["trunk", "main", "PR"],
        "docs/engineering/VERSIONING.md": ["SemVer", "Conventional Commits"],
        "docs/engineering/SPEC_FLOW.md": ["pytest-bdd", "Gherkin", "AC-"],
        "docs/engineering/DDD.md": ["aggregate", "domain", "ports"],
        "docs/engineering/RULES.md": ["DoR", "DoD", "main"],
    }
    for relative, needles in expectations.items():
        text = read(relative)
        if not text:
            continue
        lower = text.lower()
        for needle in needles:
            if needle.lower() not in lower:
                warn(f"{relative}: expected '{needle}'")


def check_adrs() -> None:
    adr_dir = path("docs/adr")
    if not adr_dir.exists():
        return
    adrs = sorted(adr_dir.glob("*.md"))
    if len(adrs) < 10:
        err(f"docs/adr: expected >= 10 ADRs, found {len(adrs)}")
    for adr in adrs:
        text = adr.read_text(encoding="utf-8")
        if "Status:" not in text:
            warn(f"docs/adr/{adr.name}: no Status field")


def check_secrets() -> None:
    patterns = {
        "GitHub token": re.compile(r"\b(?:gho_|ghp_|github_pat_)[A-Za-z0-9_]{20,}"),
        "OpenAI-style key": re.compile(r"\bsk-[A-Za-z0-9]{20,}"),
        "AWS key": re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
        "private key": re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    }
    skip_parts = {
        ".git",
        "node_modules",
        ".venv",
        ".pre-commit",
        ".uv-cache",
        ".uv-python",
        ".docker",
        ".playwright",
        "_work",
        "chat-export",
    }
    for p in ROOT.rglob("*"):
        if not p.is_file() or any(part in skip_parts for part in p.parts):
            continue
        if p.resolve() == Path(__file__).resolve():
            continue
        if p.suffix.lower() not in {".md", ".yaml", ".yml", ".sql", ".py", ".toml", ".json"}:
            continue
        try:
            text = p.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        for label, pattern in patterns.items():
            if pattern.search(text):
                err(f"{p.relative_to(ROOT)}: possible {label} detected")


def check_docs() -> None:
    decisions = read("docs/DECISIONS.md")
    for i in range(1, 11):
        if f"Q-{i:02d}" not in decisions:
            warn(f"docs/DECISIONS.md: missing Q-{i:02d}")
    ip = read("docs/legal/IP.md")
    resolved_markers = ("tbd", "deferred", "polyform noncommercial", "owner retains")
    if ip and not any(marker in ip.lower() for marker in resolved_markers):
        warn("docs/legal/IP.md: ownership status not clearly marked TBD/deferred/resolved")
    demo = read("SPEC/17_DEMO_SCRIPT.md")
    if demo and "director's cut" not in demo.lower():
        times = [int(n) for n in re.findall(r"\b(\d{1,3})\s*s\b", demo)]
        if times and max(times) > 120:
            warn(f"SPEC/17_DEMO_SCRIPT.md: timecode {max(times)}s exceeds 120s")
    test_plan = read("SPEC/18_TEST_PLAN.md")
    for needle in ("AC-16", "90", "80", "85"):
        if needle not in test_plan:
            warn(f"SPEC/18_TEST_PLAN.md: expected '{needle}'")


def main() -> int:
    require_files()
    check_yaml_everywhere()
    check_acceptance_and_features()
    check_tasks()
    check_tables()
    check_routes()
    check_agent_tools()
    check_rbac()
    check_glossary()
    check_i18n()
    check_legal()
    check_gitignore()
    check_engineering_docs()
    check_adrs()
    check_secrets()
    check_docs()

    print(f"spec_lint: {len(errors)} error(s), {len(warnings)} warning(s)")
    for message in warnings:
        print(f"WARN  {message}")
    for message in errors:
        print(f"ERROR {message}")
    if STRICT and warnings:
        return 1
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
