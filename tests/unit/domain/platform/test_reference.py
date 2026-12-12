"""Reference data: locale fallback, label completeness, and safe resolution."""

from __future__ import annotations

import pytest

from staffloop.domain.platform.reference import (
    Locale,
    LocaleCatalog,
    ReferenceCatalog,
    ReferenceLabel,
    ReferenceNamespace,
    missing_labels,
)
from staffloop.domain.shared.errors import InvariantViolation

pytestmark = pytest.mark.unit


def locales() -> LocaleCatalog:
    return LocaleCatalog.build(
        [
            Locale(code="en", bcp47="en", sort_order=3),
            Locale(code="ru", bcp47="ru", is_default=True, fallback_code="en", sort_order=1),
            Locale(code="ro", bcp47="ro", fallback_code="en", sort_order=2),
        ]
    )


def label(namespace: str, item: str, locale: str, text: str) -> ReferenceLabel:
    return ReferenceLabel(
        namespace_code=namespace,
        item_code=item,
        locale_code=locale,
        label=text,
    )


def catalog() -> ReferenceCatalog:
    return ReferenceCatalog.from_labels(
        [
            label("role", "manager", "ru", "Руководитель"),
            label("role", "manager", "ro", "Manager"),
            label("role", "manager", "en", "Manager"),
            label("role", "hr", "en", "HR"),
        ]
    )


def test_locale_catalog_requires_exactly_one_default() -> None:
    with pytest.raises(InvariantViolation):
        LocaleCatalog.build([Locale(code="en", bcp47="en")])

    with pytest.raises(InvariantViolation):
        LocaleCatalog.build(
            [
                Locale(code="en", bcp47="en", is_default=True),
                Locale(code="ru", bcp47="ru", is_default=True, fallback_code="en"),
            ]
        )


def test_locale_fallback_chain_ends_at_english() -> None:
    assert locales().chain("ru") == ("ru", "en")
    assert locales().chain("ro") == ("ro", "en")
    assert locales().chain("en") == ("en",)


def test_unknown_requested_locale_falls_back_to_default_then_english() -> None:
    assert locales().chain("de") == ("ru", "en")


def test_locale_fallback_cycle_is_rejected() -> None:
    with pytest.raises(InvariantViolation):
        LocaleCatalog.build(
            [
                Locale(code="en", bcp47="en"),
                Locale(code="ru", bcp47="ru", is_default=True, fallback_code="ro"),
                Locale(code="ro", bcp47="ro", fallback_code="ru"),
            ]
        )


def test_locale_code_and_fallback_are_validated() -> None:
    with pytest.raises(InvariantViolation):
        Locale(code="russian", bcp47="ru")
    with pytest.raises(InvariantViolation):
        Locale(code="ru", bcp47="ru", fallback_code="ru")


def test_label_resolution_prefers_the_requested_locale() -> None:
    assert catalog().label("role", "manager", "ro") == "Manager"
    assert catalog().label("role", "manager", "ru") == "Руководитель"


def test_label_resolution_falls_back_to_english_then_item_code() -> None:
    assert catalog().label("role", "hr", "ru") == "HR"
    assert catalog().label("role", "hr", "ro") == "HR"
    assert catalog().label("role", "unknown", "ru") == "unknown"


def test_duplicate_label_is_rejected() -> None:
    with pytest.raises(InvariantViolation):
        ReferenceCatalog.from_labels(
            [
                label("role", "manager", "ru", "Первый"),
                label("role", "manager", "ru", "Второй"),
            ]
        )


def test_empty_label_is_rejected() -> None:
    with pytest.raises(InvariantViolation):
        label("role", "manager", "ru", "  ")


def test_namespace_code_is_validated() -> None:
    assert ReferenceNamespace(code="role").is_extensible is False
    with pytest.raises(InvariantViolation):
        ReferenceNamespace(code="Role Names")


def test_missing_labels_reports_every_namespace_item_locale() -> None:
    missing = missing_labels(
        catalog(),
        namespaces={"role": {"manager", "hr"}, "user_status": {"active"}},
        locale_codes={"ru", "ro", "en"},
    )

    assert missing == {
        ("role", "hr", "ru"),
        ("role", "hr", "ro"),
        ("user_status", "active", "ru"),
        ("user_status", "active", "ro"),
        ("user_status", "active", "en"),
    }


def test_locale_attributes_are_validated() -> None:
    with pytest.raises(InvariantViolation):
        Locale(code="en", bcp47=" ")
    with pytest.raises(InvariantViolation):
        Locale(code="en", bcp47="en", fallback_code="english")
    with pytest.raises(InvariantViolation):
        Locale(code="en", bcp47="en", sort_order=-1)


def test_duplicate_and_empty_locale_catalogs_are_rejected() -> None:
    with pytest.raises(InvariantViolation):
        LocaleCatalog.build(
            [Locale(code="en", bcp47="en", is_default=True), Locale(code="en", bcp47="en")]
        )
    with pytest.raises(InvariantViolation):
        LocaleCatalog.build([])


def test_missing_fallback_locale_is_rejected() -> None:
    with pytest.raises(InvariantViolation):
        LocaleCatalog.build([Locale(code="en", bcp47="en", is_default=True, fallback_code="ro")])


def test_inactive_locale_falls_back_to_the_default() -> None:
    catalog = LocaleCatalog.build(
        [
            Locale(code="en", bcp47="en", sort_order=3),
            Locale(code="ru", bcp47="ru", is_default=True, fallback_code="en"),
            Locale(code="ro", bcp47="ro", fallback_code="en", is_active=False),
        ]
    )
    assert catalog.chain("ro") == ("ru", "en")


def test_inactive_default_falls_back_to_an_active_locale() -> None:
    catalog = LocaleCatalog.build(
        [
            Locale(code="en", bcp47="en", is_active=True),
            Locale(code="ru", bcp47="ru", is_default=True, fallback_code="en", is_active=False),
        ]
    )
    assert catalog.chain("ru") == ("en",)


def test_reference_label_fields_are_validated() -> None:
    with pytest.raises(InvariantViolation):
        label("Role", "manager", "ru", "Руководитель")
    with pytest.raises(InvariantViolation):
        label("role", " ", "ru", "Руководитель")
    with pytest.raises(InvariantViolation):
        label("role", "manager", "russian", "Руководитель")
