"""Localized catalog loading and message resolution (SPEC/07_I18N.yaml).

The catalogs are flat JSON objects with dotted keys; a plural message is an object keyed by
the CLDR categories of its locale. Runtime fallback is ``requested locale -> en``; a missing
key is a build-time lint failure and a strict-mode test failure, never a silent blank.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from types import MappingProxyType
from typing import Any

import structlog
from babel.core import Locale
from babel.numbers import format_decimal

LOCALES: tuple[str, ...] = ("ru", "ro", "en")
FALLBACK_LOCALE = "en"
DEFAULT_LOCALE = "ru"
FORMATTING_LOCALES: Mapping[str, str] = {
    "ru": "ru",
    "ro": "ro_MD",
    "en": "en_GB",
}
PLURAL_CATEGORIES: Mapping[str, frozenset[str]] = {
    "ru": frozenset({"one", "few", "many", "other"}),
    "ro": frozenset({"one", "few", "other"}),
    "en": frozenset({"one", "other"}),
}

ROOT = Path(__file__).resolve().parents[3]
CATALOG_DIR = ROOT / "config" / "i18n"

log = structlog.get_logger("staffloop.i18n")


class CatalogError(RuntimeError):
    """A catalog file is missing or malformed."""


class MissingTranslation(LookupError):
    """A key or plural category could not be resolved."""

    def __init__(self, key: str, locale: str) -> None:
        super().__init__(f"missing translation {key!r} for {locale!r}")
        self.key = key
        self.locale = locale


@dataclass(frozen=True, slots=True)
class Catalog:
    """One locale's messages."""

    locale: str
    messages: Mapping[str, str | Mapping[str, str]]

    def message(self, key: str) -> str | Mapping[str, str] | None:
        return self.messages.get(key)


@dataclass(frozen=True, slots=True)
class CatalogSet:
    """The three supported catalogs, addressed by locale."""

    catalogs: Mapping[str, Catalog]

    @classmethod
    def load(cls, directory: Path = CATALOG_DIR) -> CatalogSet:
        catalogs: dict[str, Catalog] = {}
        for locale in LOCALES:
            path = directory / f"{locale}.json"
            try:
                raw = json.loads(path.read_text(encoding="utf-8"))
            except FileNotFoundError as exc:
                raise CatalogError(f"missing catalog: {path}") from exc
            except json.JSONDecodeError as exc:
                raise CatalogError(f"invalid JSON in {path}: {exc}") from exc
            if not isinstance(raw, dict):
                raise CatalogError(f"catalog root must be an object: {path}")
            messages: dict[str, str | Mapping[str, str]] = {}
            for key, value in raw.items():
                if isinstance(value, str):
                    messages[key] = value
                elif isinstance(value, dict) and all(
                    isinstance(item, str) for item in value.values()
                ):
                    messages[key] = MappingProxyType(dict(value))
                else:
                    raise CatalogError(f"invalid value for {locale}.{key}")
            catalogs[locale] = Catalog(locale=locale, messages=MappingProxyType(messages))
        return cls(catalogs=MappingProxyType(catalogs))

    def catalog(self, locale: str) -> Catalog:
        return self.catalogs[locale]


def formatting_locale(locale: str) -> str:
    return FORMATTING_LOCALES.get(locale, FORMATTING_LOCALES[FALLBACK_LOCALE])


def resolve_locale(candidate: str | None, *, fallback: str = DEFAULT_LOCALE) -> str:
    """Return a supported locale; unknown values fall back to the configured default."""
    if candidate in LOCALES:
        return str(candidate)
    if candidate:
        log.warning("i18n.unknown_locale", locale=candidate)
    return fallback if fallback in LOCALES else DEFAULT_LOCALE


class Translator:
    """Resolve one locale (with ``en`` fallback) and interpolate named placeholders."""

    def __init__(
        self,
        catalogs: CatalogSet,
        locale: str,
        *,
        strict: bool = False,
    ) -> None:
        self._catalogs = catalogs
        self.locale = resolve_locale(locale)
        self._strict = strict

    def has(self, key: str) -> bool:
        return (
            self._catalogs.catalog(self.locale).message(key) is not None
            or self._catalogs.catalog(FALLBACK_LOCALE).message(key) is not None
        )

    def t(self, key: str, /, **params: object) -> str:
        """Return the translated string, falling back to English."""
        resolved = self._resolve(key)
        if isinstance(resolved, Mapping):
            return self._plural(key, resolved, params)
        return self._interpolate(resolved, params)

    def _resolve(self, key: str) -> str | Mapping[str, str]:
        value = self._catalogs.catalog(self.locale).message(key)
        if value is not None:
            return value
        if self._strict and self.locale != FALLBACK_LOCALE:
            raise MissingTranslation(key, self.locale)
        fallback = self._catalogs.catalog(FALLBACK_LOCALE).message(key)
        if fallback is None:
            if self._strict:
                raise MissingTranslation(key, self.locale)
            log.error("i18n.missing", key=key, locale=self.locale)
            return key
        log.warning("i18n.fallback", key=key, locale=self.locale, fallback=FALLBACK_LOCALE)
        return fallback

    def _plural(
        self,
        key: str,
        message: Mapping[str, str],
        params: Mapping[str, object],
    ) -> str:
        count = params.get("n")
        if isinstance(count, bool) or not isinstance(count, int | float | Decimal):
            raise MissingTranslation(key, self.locale)
        if isinstance(count, Decimal):
            if count == count.to_integral_value():
                count = int(count)
        elif isinstance(count, float) and count.is_integer():
            count = int(count)
        category = Locale.parse(formatting_locale(self.locale)).plural_form(count)
        template = message.get(category) or message.get("other")
        if template is None:
            if self._strict:
                raise MissingTranslation(key, self.locale)
            log.error("i18n.missing_category", key=key, locale=self.locale, category=category)
            return key
        localized = dict(params)
        localized["n"] = format_decimal(
            count,
            locale=formatting_locale(self.locale),
            decimal_quantization=False,
        )
        return self._interpolate(template, localized)

    @staticmethod
    def _interpolate(template: str, params: Mapping[str, object]) -> str:
        try:
            return template.format_map(_StrictMapping(params))
        except KeyError as exc:
            log.error("i18n.missing_placeholder", placeholder=str(exc))
            raise MissingTranslation(str(exc.args[0]), "catalog") from exc


class _StrictMapping(dict[str, object]):
    """A format mapping that reports the missing name instead of rendering ``{name}``."""

    def __missing__(self, key: str) -> object:
        raise KeyError(key)


def make_translator(
    catalogs: CatalogSet,
    locale: str,
    *,
    strict: bool = False,
) -> Translator:
    return Translator(catalogs, locale, strict=strict)


def load_catalogs(directory: Path | None = None) -> CatalogSet:
    return CatalogSet.load(directory or CATALOG_DIR)


def catalog_payload(locale: str) -> dict[str, Any]:
    """Return a plain JSON-serialisable catalog (used by tests and tooling)."""
    catalogs = load_catalogs()
    return {
        key: dict(value) if isinstance(value, Mapping) else value
        for key, value in catalogs.catalog(locale).messages.items()
    }
