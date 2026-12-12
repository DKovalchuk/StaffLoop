"""Reference data: locales, namespaces, and translated dictionary labels.

Reference labels are not a generic entity-translation table. They translate dictionary items
(role codes, statuses, absence types, pay codes) into the UI locales. Resolution is
``requested locale -> English -> item code`` and never an empty string.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from types import MappingProxyType

from staffloop.domain.shared.errors import InvariantViolation

_LOCALE = re.compile(r"^[a-z]{2}(-[A-Z]{2})?$")
_NAMESPACE = re.compile(r"^[a-z][a-z0-9_]*$")
DEFAULT_LOCALE = "en"


@dataclass(frozen=True, slots=True, kw_only=True)
class Locale:
    """UI/reference locale with a fallback edge."""

    code: str
    bcp47: str
    is_default: bool = False
    fallback_code: str | None = None
    sort_order: int = 0
    is_active: bool = True

    def __post_init__(self) -> None:
        if not _LOCALE.match(self.code):
            raise InvariantViolation("locale.code.invalid", details={"code": self.code})
        if not self.bcp47.strip():
            raise InvariantViolation("locale.bcp47.empty")
        if self.fallback_code is not None and not _LOCALE.match(self.fallback_code):
            raise InvariantViolation("locale.fallback.invalid")
        if self.fallback_code == self.code:
            raise InvariantViolation("locale.fallback.self")
        if self.sort_order < 0:
            raise InvariantViolation("locale.sort_order.negative")


@dataclass(frozen=True, slots=True)
class LocaleCatalog:
    """Validated locale set with a terminating fallback chain."""

    by_code: Mapping[str, Locale]

    @classmethod
    def build(cls, locales: Iterable[Locale]) -> LocaleCatalog:
        by_code: dict[str, Locale] = {}
        for locale in locales:
            if locale.code in by_code:
                raise InvariantViolation("locale.duplicate", details={"code": locale.code})
            by_code[locale.code] = locale
        if not by_code:
            raise InvariantViolation("locale.catalog.empty")
        defaults = [locale for locale in by_code.values() if locale.is_default]
        if len(defaults) != 1:
            raise InvariantViolation("locale.default.count")
        for locale in by_code.values():
            if locale.fallback_code is not None and locale.fallback_code not in by_code:
                raise InvariantViolation(
                    "locale.fallback.missing",
                    details={"code": locale.code, "fallback": locale.fallback_code},
                )
        catalog = cls(by_code=MappingProxyType(by_code))
        for locale in by_code.values():
            catalog.chain(locale.code)
        return catalog

    @property
    def default(self) -> Locale:
        return next(locale for locale in self.by_code.values() if locale.is_default)

    def chain(self, requested: str | None) -> tuple[str, ...]:
        """Resolve requested -> fallback edges -> default -> English, without cycles."""
        start = self.by_code.get(requested or "")
        if start is None or not start.is_active:
            start = self.default
        if not start.is_active:
            start = next((item for item in self.by_code.values() if item.is_active), start)

        chain: list[str] = []
        current: Locale | None = start
        while current is not None:
            if current.code in chain:
                raise InvariantViolation(
                    "locale.fallback.cycle",
                    details={"code": current.code, "chain": list(chain)},
                )
            chain.append(current.code)
            current = (
                self.by_code.get(current.fallback_code)
                if current.fallback_code is not None
                else None
            )

        if DEFAULT_LOCALE in self.by_code and DEFAULT_LOCALE not in chain:
            chain.append(DEFAULT_LOCALE)
        return tuple(chain)


@dataclass(frozen=True, slots=True, kw_only=True)
class ReferenceNamespace:
    """A dictionary whose item codes may be code-owned or admin-extensible."""

    code: str
    is_extensible: bool = False
    description: str | None = None

    def __post_init__(self) -> None:
        if not _NAMESPACE.match(self.code):
            raise InvariantViolation("reference.namespace.invalid", details={"code": self.code})


@dataclass(frozen=True, slots=True, kw_only=True)
class ReferenceLabel:
    """One translated item label."""

    namespace_code: str
    item_code: str
    locale_code: str
    label: str
    description: str | None = None

    def __post_init__(self) -> None:
        if not _NAMESPACE.match(self.namespace_code):
            raise InvariantViolation(
                "reference.namespace.invalid", details={"code": self.namespace_code}
            )
        if not self.item_code.strip():
            raise InvariantViolation("reference.item.empty")
        if not _LOCALE.match(self.locale_code):
            raise InvariantViolation("reference.locale.invalid", details={"code": self.locale_code})
        if not self.label.strip():
            raise InvariantViolation("reference.label.empty")


@dataclass(frozen=True, slots=True)
class ReferenceCatalog:
    """Labels indexed by namespace, item, and locale."""

    labels: Mapping[tuple[str, str], Mapping[str, ReferenceLabel]]

    @classmethod
    def from_labels(cls, labels: Iterable[ReferenceLabel]) -> ReferenceCatalog:
        indexed: dict[tuple[str, str], dict[str, ReferenceLabel]] = {}
        for label in labels:
            item = indexed.setdefault((label.namespace_code, label.item_code), {})
            if label.locale_code in item:
                raise InvariantViolation(
                    "reference.label.duplicate",
                    details={
                        "namespace": label.namespace_code,
                        "item": label.item_code,
                        "locale": label.locale_code,
                    },
                )
            item[label.locale_code] = label
        return cls(
            labels=MappingProxyType(
                {key: MappingProxyType(value) for key, value in indexed.items()}
            )
        )

    def has(self, namespace: str, item: str, locale: str) -> bool:
        return locale in self.labels.get((namespace, item), {})

    def label(
        self,
        namespace: str,
        item: str,
        requested_locale: str | None,
        *,
        default_locale: str = DEFAULT_LOCALE,
    ) -> str:
        """Return the best translation, falling back to English and then the item code."""
        translations = self.labels.get((namespace, item), {})
        for locale in (requested_locale, default_locale):
            if locale is not None and locale in translations:
                return translations[locale].label
        return item


def missing_labels(
    catalog: ReferenceCatalog,
    *,
    namespaces: Mapping[str, Iterable[str]],
    locale_codes: Iterable[str],
) -> set[tuple[str, str, str]]:
    """Return every required ``(namespace, item, locale)`` that has no label."""
    required_locales = tuple(locale_codes)
    missing: set[tuple[str, str, str]] = set()
    for namespace, items in namespaces.items():
        for item in items:
            for locale in required_locales:
                if not catalog.has(namespace, item, locale):
                    missing.add((namespace, item, locale))
    return missing
