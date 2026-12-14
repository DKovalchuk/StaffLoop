"""Static catalog-usage scan: literal keys must exist in ru/ro/en (T12, AC-08)."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from staffloop.domain.hiring.onboarding import ONBOARDING_CHECKLIST
from staffloop.i18n.catalog import LOCALES, CatalogSet, load_catalogs

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[2]

# Literal calls: t("namespace.key") in templates, translator.t("namespace.key") in Python.
_TEMPLATE_LITERAL = re.compile(r'\bt\(\s*["\']([a-z][a-z0-9_.]*)["\']')
_PYTHON_LITERAL = re.compile(r'\.t\(\s*["\']([a-z][a-z0-9_.]*)["\']')
# A concatenated prefix, e.g. t("status.request." ~ status). The suffix is data-driven.
_TEMPLATE_PREFIX = re.compile(r'\bt\(\s*["\']([a-z][a-z0-9_]*\.)["\']\s*~')
_PYTHON_CALL = re.compile(r"\.t\(\s*([^)\n]*)\)")

# Dynamic template keys are not statically resolvable. Each prefix is allowlisted with its
# producer; a new concatenation must be added here so the gap is reviewed, not silent.
DYNAMIC_TEMPLATE_PREFIXES = {
    "absence_type.",  # absence type constant from SPEC/03, rendered in cards/calendars
    "docs.field.",  # render-context field path mirrored from the DOCX field map
    "docs.term.",  # contract term value localized on P13
    "document.family.",  # document family enum
    "document.status.",  # document lifecycle status enum
    "events.kind.",  # event kind constant from the workspace mock data
    "growth.review_status.",  # review status constant built by the growth page
    "growth.status.",  # goal status constant built by the growth page
    "hiring.candidates.next.",  # candidate status -> next action map in the template
    "hiring.candidates.source.",  # candidate source enum
    "hiring.interview.mode.",  # interview mode enum
    "hiring.status.",  # requisition status enum
    "hiring.term_type.",  # contract term enum
    "offboarding.evidence.",  # evidence document family enum
    "offboarding.status.",  # offboarding case status enum
    "offboarding.task_status.",  # lifecycle task status enum
    "offboarding.trigger.",  # resignation trigger enum
    "role.",  # role code from the seeded profile
    "status.absence.",  # absence status enum
    "status.candidate.",  # candidate status enum
    "status.request.",  # request status enum
    "trace.role.",  # actor role in the trace viewer
    "units.label.",  # unit kind enum
}

# Dynamic Python calls are data-driven keys produced by validated code. Key = file name and
# the exact call argument; a new dynamic call site must be reviewed and added here.
DYNAMIC_PYTHON_CALLS = {
    ("errors.py", "title_key"),  # STATUS_KEYS map in errors.py
    ("errors.py", "special"),  # optional status-specific override
    ("errors.py", "detail_key"),  # detail key from the same map
    ("hiring_pages.py", "key"),  # validated flash key, guarded by translator.has()
    ("hiring_pages.py", 'f"hiring.candidates.error.{code}"'),  # error code from ApplicationError
    ("hiring_pages.py", 'f"hiring.interview.error.{code}"'),  # error code from ApplicationError
    ("hiring_pages.py", 'f"hiring.scorecard.error.{code}"'),  # error code from ApplicationError
    ("layout.py", "key"),  # navigation key from the layout data
    ("layout.py", 'f"role.{persona.role_code}"'),  # seeded role code, guarded by has()
    ("layout.py", "error_key"),  # flash error key, guarded by has()
    ("manager_pages.py", "key"),  # reason key from the policy explanation
    ("offboarding_pages.py", "key"),  # task error key, guarded by has()
    ("pages.py", 'f"role.{persona.role_code}"'),  # seeded role code, guarded by has()
    ("render.py", "key"),  # flash key from the FLASH_KEYS map
    ("request_pages.py", "key"),  # status/error key guarded by has()
    ("request_pages.py", 'f"requests.error.{code}"'),  # ApplicationError code
    ("request_pages.py", 'f"resignation.error.{code}"'),  # ApplicationError code
    ("trace_pages.py", "key"),  # decision-trace key guarded by has()
    ("workspace_pages.py", 'f"role.{code}"'),  # role code, guarded by has()
}


def scan_literal_keys(root: Path = ROOT) -> dict[str, set[str]]:
    """Map every literal translation key to the files that use it."""
    found: dict[str, set[str]] = {}
    templates = root / "templates"
    if templates.exists():
        for path in templates.rglob("*.html"):
            for key in _TEMPLATE_LITERAL.findall(path.read_text(encoding="utf-8")):
                if not key.endswith("."):  # concatenated prefix, covered by the dynamic allowlist
                    found.setdefault(key, set()).add(str(path.relative_to(root)))
    web_sources = root / "src" / "staffloop" / "interfaces" / "web"
    if web_sources.exists():
        for path in web_sources.rglob("*.py"):
            for key in _PYTHON_LITERAL.findall(path.read_text(encoding="utf-8")):
                if not key.endswith("."):
                    found.setdefault(key, set()).add(str(path.relative_to(root)))
    return found


def scan_dynamic_template_prefixes(root: Path = ROOT) -> set[str]:
    templates = root / "templates"
    if not templates.exists():
        return set()
    prefixes: set[str] = set()
    for path in templates.rglob("*.html"):
        prefixes.update(_TEMPLATE_PREFIX.findall(path.read_text(encoding="utf-8")))
    return prefixes


def scan_dynamic_python_calls(root: Path = ROOT) -> set[tuple[str, str]]:
    calls: set[tuple[str, str]] = set()
    web_sources = root / "src" / "staffloop" / "interfaces" / "web"
    if not web_sources.exists():
        return calls
    for path in web_sources.rglob("*.py"):
        for match in _PYTHON_CALL.finditer(path.read_text(encoding="utf-8")):
            argument = match.group(1).strip()
            if argument and not argument.startswith(("'", '"')):
                calls.add((path.name, argument))
    return calls


def missing_keys(keys: dict[str, set[str]], catalogs: CatalogSet) -> dict[str, list[str]]:
    return {
        key: [locale for locale in LOCALES if catalogs.catalog(locale).message(key) is None]
        for key in sorted(keys)
        if any(catalogs.catalog(locale).message(key) is None for locale in LOCALES)
    }


@pytest.fixture(scope="module")
def catalogs() -> CatalogSet:
    return load_catalogs()


def test_every_literal_translation_key_exists_in_all_locales(catalogs: CatalogSet) -> None:
    found = scan_literal_keys()
    missing = missing_keys(found, catalogs)

    assert found, "the scanner found no translation calls"
    assert missing == {}, {key: found[key] for key in missing}


def test_onboarding_checklist_keys_exist_in_all_locales(catalogs: CatalogSet) -> None:
    keys = {spec.key for spec in ONBOARDING_CHECKLIST}
    missing = {
        key: [locale for locale in LOCALES if catalogs.catalog(locale).message(key) is None]
        for key in sorted(keys)
        if any(catalogs.catalog(locale).message(key) is None for locale in LOCALES)
    }

    assert missing == {}, missing
    for key in keys:
        for locale in LOCALES:
            message = catalogs.catalog(locale).message(key)
            assert isinstance(message, str) and message.strip(), (locale, key)


def test_dynamic_template_keys_are_allowlisted() -> None:
    found = scan_dynamic_template_prefixes()
    assert found <= DYNAMIC_TEMPLATE_PREFIXES, found - DYNAMIC_TEMPLATE_PREFIXES


def test_dynamic_python_keys_are_allowlisted() -> None:
    found = scan_dynamic_python_calls()
    assert found <= DYNAMIC_PYTHON_CALLS, found - DYNAMIC_PYTHON_CALLS


def test_scanner_reports_a_missing_key_on_a_fixture(tmp_path: Path, catalogs: CatalogSet) -> None:
    templates = tmp_path / "templates"
    templates.mkdir()
    (templates / "fixture.html").write_text(
        '<p>{{ t("missing.key") }}</p>\n<p>{{ t("nav.cabinet") }}</p>\n', encoding="utf-8"
    )

    found = scan_literal_keys(tmp_path)

    assert set(found) == {"missing.key", "nav.cabinet"}
    assert missing_keys(found, catalogs) == {"missing.key": ["ru", "ro", "en"]}
