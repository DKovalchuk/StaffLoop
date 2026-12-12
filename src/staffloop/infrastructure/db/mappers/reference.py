"""Explicit mappers for locale and reference-label rows."""

from __future__ import annotations

from typing import Any

from staffloop.domain.platform.reference import Locale, ReferenceLabel, ReferenceNamespace


def locale_to_domain(row: Any) -> Locale:
    return Locale(
        code=row.code,
        bcp47=row.bcp47,
        is_default=row.is_default,
        fallback_code=row.fallback_code,
        sort_order=row.sort_order,
        is_active=row.is_active,
    )


def namespace_to_domain(row: Any) -> ReferenceNamespace:
    return ReferenceNamespace(
        code=row.code,
        is_extensible=row.is_extensible,
        description=row.description,
    )


def label_to_domain(row: Any) -> ReferenceLabel:
    return ReferenceLabel(
        namespace_code=row.namespace_code,
        item_code=row.item_code,
        locale_code=row.locale_code,
        label=row.label,
        description=row.description,
    )
