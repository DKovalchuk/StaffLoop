"""Minimal i18n catalog lint.

T01 provides the contract placeholder; T12 expands this to full JSON catalogs, plural rules
and missing-key checks. It already validates the machine-readable glossary so the glossary
cannot silently lose a locale.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

GLOSSARY_PATH = Path("config/i18n/glossary.yaml")
LOCALES = ("ru", "ro", "en")
MIN_TERMS = 30


def _terms(data: Any) -> list[dict[str, Any]]:
    if not isinstance(data, dict):
        return []
    glossary = data.get("glossary")
    raw = glossary.get("terms") if isinstance(glossary, dict) else data.get("terms")
    if not isinstance(raw, list):
        return []
    return [item for item in raw if isinstance(item, dict)]


def lint_glossary(path: Path = GLOSSARY_PATH) -> list[str]:
    """Return human-readable errors for a glossary file."""
    if not path.exists():
        return [f"missing glossary: {path}"]
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    terms = _terms(data)
    errors: list[str] = []
    seen: set[str] = set()
    for item in terms:
        key = item.get("key") or item.get("id")
        if not key:
            errors.append("glossary term without key/id")
            continue
        if key in seen:
            errors.append(f"duplicate glossary key: {key}")
        seen.add(key)
        for locale in LOCALES:
            if not item.get(locale):
                errors.append(f"{key}: missing {locale}")
    if len(terms) < MIN_TERMS:
        errors.append(f"glossary has {len(terms)} terms; expected at least {MIN_TERMS}")
    return errors


def main() -> int:
    errors = lint_glossary()
    for error in errors:
        print(f"i18n-lint: ERROR {error}")
    if errors:
        return 1
    print("i18n-lint: ok")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
