"""i18n unit tests: catalogs, plural categories, fallback, and format vectors (AC-08)."""

from __future__ import annotations

import json
import shutil
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from staffloop.i18n.catalog import (
    CatalogSet,
    MissingTranslation,
    Translator,
    load_catalogs,
    resolve_locale,
)
from staffloop.i18n.formatting import Formatters
from staffloop.i18n.lint import lint_catalog_set, lint_glossary

pytestmark = pytest.mark.unit

CATALOG_DIR = Path(__file__).resolve().parents[2] / "config" / "i18n"


@pytest.fixture(scope="module")
def catalogs() -> CatalogSet:
    return load_catalogs(CATALOG_DIR)


def _translator(catalogs: CatalogSet, locale: str) -> Translator:
    return Translator(catalogs, locale)


@pytest.mark.parametrize(
    ("count", "expected"),
    [
        (1, {"ru": "1 заявка", "ro": "1 cerere", "en": "1 request"}),
        (2, {"ru": "2 заявки", "ro": "2 cereri", "en": "2 requests"}),
        (5, {"ru": "5 заявок", "ro": "5 cereri", "en": "5 requests"}),
        (19, {"ru": "19 заявок", "ro": "19 cereri", "en": "19 requests"}),
        (20, {"ru": "20 заявок", "ro": "20 de cereri", "en": "20 requests"}),
        (101, {"ru": "101 заявка", "ro": "101 cereri", "en": "101 requests"}),
    ],
)
def test_requests_count_plural_vectors(
    catalogs: CatalogSet, count: int, expected: dict[str, str]
) -> None:
    for locale, value in expected.items():
        assert _translator(catalogs, locale).t("requests.count", n=count) == value


@pytest.mark.parametrize(
    ("count", "expected"),
    [
        (1, {"ru": "Остался 1 день", "ro": "A rămas 1 zi", "en": "1 day left"}),
        (2, {"ru": "Осталось 2 дня", "ro": "Au rămas 2 zile", "en": "2 days left"}),
        (5, {"ru": "Осталось 5 дней", "ro": "Au rămas 5 zile", "en": "5 days left"}),
        (19, {"ru": "Осталось 19 дней", "ro": "Au rămas 19 zile", "en": "19 days left"}),
        (20, {"ru": "Осталось 20 дней", "ro": "Au rămas 20 de zile", "en": "20 days left"}),
        (101, {"ru": "Остался 101 день", "ro": "Au rămas 101 zile", "en": "101 days left"}),
    ],
)
def test_balance_days_left_plural_vectors(
    catalogs: CatalogSet, count: int, expected: dict[str, str]
) -> None:
    for locale, value in expected.items():
        assert _translator(catalogs, locale).t("cabinet.balance.days_left", n=count) == value


@pytest.mark.parametrize(
    ("count", "expected"),
    [
        (1, {"ru": "1 календарный день", "ro": "1 zi calendaristică", "en": "1 calendar day"}),
        (2, {"ru": "2 календарных дня", "ro": "2 zile calendaristice", "en": "2 calendar days"}),
        (5, {"ru": "5 календарных дней", "ro": "5 zile calendaristice", "en": "5 calendar days"}),
        (
            19,
            {"ru": "19 календарных дней", "ro": "19 zile calendaristice", "en": "19 calendar days"},
        ),
        (
            20,
            {
                "ru": "20 календарных дней",
                "ro": "20 de zile calendaristice",
                "en": "20 calendar days",
            },
        ),
        (
            101,
            {
                "ru": "101 календарный день",
                "ro": "101 zile calendaristice",
                "en": "101 calendar days",
            },
        ),
    ],
)
def test_calendar_days_plural_vectors(
    catalogs: CatalogSet, count: int, expected: dict[str, str]
) -> None:
    for locale, value in expected.items():
        assert _translator(catalogs, locale).t("units.calendar_days", n=count) == value


def test_integral_decimal_uses_the_integer_plural_category(catalogs: CatalogSet) -> None:
    assert (
        Translator(catalogs, "ru").t("cabinet.balance.days_left", n=Decimal("14.00"))
        == "Осталось 14 дней"
    )


@pytest.mark.parametrize("locale", ["ru", "ro", "en"])
def test_trivial_plural_decimal_falls_through_to_other(catalogs: CatalogSet, locale: str) -> None:
    rendered = _translator(catalogs, locale).t("units.calendar_days", n=1.5)
    assert "1" in rendered


def test_fallback_to_english_and_strict_missing(catalogs: CatalogSet, tmp_path: Path) -> None:
    for locale in ("ru", "ro", "en"):
        shutil.copy(CATALOG_DIR / f"{locale}.json", tmp_path / f"{locale}.json")
    ru = json.loads((tmp_path / "ru.json").read_text(encoding="utf-8"))
    removed = ru.pop("nav.cabinet")
    (tmp_path / "ru.json").write_text(
        json.dumps(ru, ensure_ascii=False, sort_keys=True, indent=2) + "\n", encoding="utf-8"
    )
    loaded = CatalogSet.load(tmp_path)
    assert Translator(loaded, "ru").t("nav.cabinet") == "Cabinet"
    with pytest.raises(MissingTranslation):
        Translator(loaded, "ru", strict=True).t("nav.cabinet")
    assert removed == "Кабинет"


def test_unknown_locale_falls_back_to_default() -> None:
    assert resolve_locale("de") == "ru"
    assert resolve_locale(None) == "ru"
    assert resolve_locale("ro") == "ro"


def test_missing_placeholder_is_an_error(catalogs: CatalogSet) -> None:
    translator = Translator(catalogs, "en", strict=True)
    with pytest.raises(MissingTranslation):
        translator.t("auth.rate_limited")


def _formatters(locale: str, catalogs: CatalogSet) -> Formatters:
    return Formatters(locale=locale, translator=Translator(catalogs, locale))


@pytest.mark.parametrize(
    ("locale", "expected"),
    [
        ("ru", "1\u00a0234\u00a0567,891"),
        ("ro", "1.234.567,891"),
        ("en", "1,234,567.891"),
    ],
)
def test_decimal_format_vectors(catalogs: CatalogSet, locale: str, expected: str) -> None:
    assert _formatters(locale, catalogs).decimal(Decimal("1234567.891")) == expected


@pytest.mark.parametrize(
    ("locale", "expected"),
    [
        ("ru", "1\u00a0234,50\u00a0MDL"),
        ("ro", "1.234,50\u00a0MDL"),
        ("en", "1,234.50\u00a0MDL"),
    ],
)
def test_money_format_vectors(catalogs: CatalogSet, locale: str, expected: str) -> None:
    assert _formatters(locale, catalogs).money(Decimal("1234.5")) == expected


@pytest.mark.parametrize(
    ("locale", "expected"),
    [("ru", "26\u00a0%"), ("ro", "26\u00a0%"), ("en", "26%")],
)
def test_percent_format_vectors(catalogs: CatalogSet, locale: str, expected: str) -> None:
    assert _formatters(locale, catalogs).percent(0.256) == expected


@pytest.mark.parametrize(
    ("locale", "expected"),
    [
        ("ru", "8 марта 2026"),
        ("ro", "8 martie 2026"),
        ("en", "8 March 2026"),
    ],
)
def test_date_format_vectors(catalogs: CatalogSet, locale: str, expected: str) -> None:
    fmt = _formatters(locale, catalogs)
    assert fmt.date_short(date(2026, 3, 8)) == "08.03.2026"
    assert fmt.date_long(date(2026, 3, 8)) == expected


def test_datetime_is_rendered_in_chisinau(catalogs: CatalogSet) -> None:
    instant = datetime(2026, 3, 8, 12, 5, tzinfo=ZoneInfo("UTC"))
    assert _formatters("ro", catalogs).datetime(instant) == "08.03.2026 14:05"


def test_catalog_and_glossary_lint_is_clean() -> None:
    assert lint_glossary(CATALOG_DIR.parent / "i18n" / "glossary.yaml") == []
    assert lint_catalog_set(CATALOG_DIR) == []
