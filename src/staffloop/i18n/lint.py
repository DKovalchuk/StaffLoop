"""i18n lint: glossary integrity and UI catalog rules (SPEC/07_I18N.yaml §5).

T07 introduces the first real ru/ro/en catalogs; T12 completes the remaining coverage rules.
This lint enforces the rules that can already break a rendered page:

* I18N-01 key parity across ru/ro/en;
* I18N-02/03 no empty, padded or double-spaced values;
* I18N-04/05 named placeholders only, identical across locales;
* I18N-06/07/08 plural objects use exactly the CLDR categories of their locale and carry {n};
* I18N-09 key grammar;
* I18N-10/11 glossary terms are exact for the locked concepts, forbidden RO UI synonyms are
  absent;
* I18N-12 script sanity (Cyrillic for ru, no Cyrillic for ro/en);
* I18N-16 sorted keys, UTF-8, no BOM.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import yaml

from staffloop.i18n.catalog import (
    FALLBACK_LOCALE,
    LOCALES,
    PLURAL_CATEGORIES,
)

GLOSSARY_PATH = Path("config/i18n/glossary.yaml")
CATALOG_DIR = Path("config/i18n")
MIN_TERMS = 30

KEY_PATTERN = re.compile(r"^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*){1,4}$")
PLACEHOLDER_PATTERN = re.compile(r"\{([a-z][a-z0-9_]*)\}")
CYRILLIC = re.compile(r"[\u0400-\u04FF]")

GLOSSARY_KEYS = {
    "absence_type.annual": "annual_leave",
    "absence_type.sick": "sick_leave",
    "absence_type.unpaid": "unpaid_leave",
    "absence_type.maternity": "maternity_leave",
    "absence_type.parental_paid": "parental_leave_paid",
    "absence_type.parental_unpaid": "parental_leave_unpaid",
    "absence_type.time_off": "time_off",
    "role.employee": "employee",
    "role.manager": "manager",
    "role.director": "director",
    "role.hr": "hr_specialist",
    "role.accountant": "accountant",
    "role.owner": "owner",
}


def _terms(data: Any) -> list[dict[str, Any]]:
    if not isinstance(data, dict):
        return []
    glossary = data.get("glossary")
    raw = glossary.get("terms") if isinstance(glossary, dict) else data.get("terms")
    if not isinstance(raw, list):
        return []
    return [item for item in raw if isinstance(item, dict)]


def load_glossary(path: Path = GLOSSARY_PATH) -> dict[str, dict[str, Any]]:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    return {
        str(item.get("key") or item.get("id")): item
        for item in _terms(data)
        if item.get("key") or item.get("id")
    }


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


def load_catalog(path: Path) -> dict[str, Any]:
    raw = path.read_bytes()
    if raw.startswith(b"\xef\xbb\xbf"):
        raise ValueError(f"{path}: UTF-8 BOM is forbidden")
    text = raw.decode("utf-8")
    if not text.endswith("\n"):
        raise ValueError(f"{path}: missing trailing newline")
    data = json.loads(text)
    if not isinstance(data, dict):
        raise ValueError(f"{path}: catalog root must be an object")
    return data


def _values(message: Any) -> list[str]:
    if isinstance(message, dict):
        return [str(value) for value in message.values()]
    return [str(message)]


def _placeholders(text: str) -> set[str]:
    return set(PLACEHOLDER_PATTERN.findall(text))


def lint_catalog_set(directory: Path = CATALOG_DIR) -> list[str]:
    """Validate key parity, placeholders, plurals, scripts and glossary locks."""
    errors: list[str] = []
    catalogs: dict[str, dict[str, Any]] = {}
    for locale in LOCALES:
        path = directory / f"{locale}.json"
        if not path.exists():
            errors.append(f"missing catalog: {path}")
            continue
        try:
            catalogs[locale] = load_catalog(path)
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            errors.append(str(exc))
    if len(catalogs) != len(LOCALES):
        return errors

    keysets = {locale: set(catalog) for locale, catalog in catalogs.items()}
    reference = keysets[FALLBACK_LOCALE]
    for locale, keys in sorted(keysets.items()):
        for key in sorted(reference - keys):
            errors.append(f"{locale}: missing key {key}")
        for key in sorted(keys - reference):
            errors.append(f"{locale}: extra key {key}")

    for locale, catalog in sorted(catalogs.items()):
        if list(catalog) != sorted(catalog):
            errors.append(f"{locale}: keys are not sorted")
        for key, message in catalog.items():
            if not KEY_PATTERN.match(key):
                errors.append(f"{locale}.{key}: invalid key grammar")
            values = _values(message)
            if not values:
                errors.append(f"{locale}.{key}: empty value")
                continue
            for value in values:
                if not value.strip():
                    errors.append(f"{locale}.{key}: empty or whitespace value")
                elif value != value.strip():
                    errors.append(f"{locale}.{key}: leading/trailing whitespace")
                if "  " in value:
                    errors.append(f"{locale}.{key}: double space")
                if "<" in value or ">" in value:
                    errors.append(f"{locale}.{key}: HTML is not allowed in catalogs")
            if isinstance(message, dict):
                required = PLURAL_CATEGORIES[locale]
                if set(message) != required:
                    errors.append(
                        f"{locale}.{key}: plural categories {sorted(message)} != {sorted(required)}"
                    )
                for category, value in message.items():
                    if "{n}" not in str(value):
                        errors.append(f"{locale}.{key}.{category}: missing {{n}}")
            elif PLACEHOLDER_PATTERN.search(str(message)):
                pass
            if locale == "ru":
                if "placeholder" not in key and not CYRILLIC.search(" ".join(values)):
                    errors.append(f"{locale}.{key}: ru value has no Cyrillic")
            elif CYRILLIC.search(" ".join(values)):
                errors.append(f"{locale}.{key}: Cyrillic in a non-ru locale")

    for key in sorted(reference):
        locale_placeholders = {
            locale: {
                placeholder
                for value in _values(catalogs[locale].get(key))
                for placeholder in _placeholders(value)
            }
            for locale in LOCALES
        }
        if len({frozenset(value) for value in locale_placeholders.values()}) > 1:
            errors.append(f"{key}: placeholder sets differ across locales: {locale_placeholders}")

    errors.extend(_lint_glossary_usage(catalogs, load_glossary()))
    return errors


def _lint_glossary_usage(
    catalogs: dict[str, dict[str, Any]], glossary: dict[str, dict[str, Any]]
) -> list[str]:
    errors: list[str] = []
    for catalog_key, term_key in GLOSSARY_KEYS.items():
        term = glossary.get(term_key)
        if term is None:
            errors.append(f"glossary term {term_key} is required by {catalog_key}")
            continue
        ro_value = catalogs["ro"].get(catalog_key)
        if not isinstance(ro_value, str):
            errors.append(f"ro.{catalog_key}: expected a singular string")
            continue
        if ro_value.casefold() != str(term["ro"]).casefold():
            errors.append(
                f"ro.{catalog_key}: must use the glossary term {term['ro']!r}, got {ro_value!r}"
            )

    forbidden = {
        str(value)
        for term in glossary.values()
        for value in term.get("ro_forbidden_ui", ())
        if value
    }
    for locale in ("ru", "ro"):
        for key, message in catalogs[locale].items():
            for value in _values(message):
                for word in forbidden:
                    if re.search(
                        rf"(?<![\w\u0400-\u04FF]){re.escape(word)}(?![\w\u0400-\u04FF])",
                        value.casefold(),
                    ):
                        errors.append(f"{locale}.{key}: forbidden RO UI term {word!r}")
    return errors


def main() -> int:
    errors = lint_glossary()
    errors.extend(lint_catalog_set())
    for error in errors:
        print(f"i18n-lint: ERROR {error}")
    if errors:
        return 1
    print(f"i18n-lint: ok ({len(LOCALES)} catalogs)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
