"""Locale-aware formatting helpers (SPEC/07_I18N.yaml §7).

Templates never call ``strftime``, never concatenate a number and a unit by hand, and never
build date ranges from separately formatted dates plus fixed punctuation. The timezone is
always ``Europe/Chisinau`` for business dates.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from datetime import datetime as DateTime
from decimal import Decimal
from zoneinfo import ZoneInfo

from babel.dates import format_date as babel_format_date
from babel.dates import format_datetime as babel_format_datetime
from babel.numbers import format_currency, format_decimal, format_percent

from staffloop.i18n.catalog import Translator, formatting_locale

BUSINESS_TIMEZONE = "Europe/Chisinau"
CHISINAU = ZoneInfo(BUSINESS_TIMEZONE)

SHORT_DATE = "dd.MM.y"
LONG_DATE = "d MMMM y"
MONTH_YEAR = "LLLL y"
DATETIME = "dd.MM.y HH:mm"
MONEY_FORMAT = "#,##0.00\u00a0\u00a4\u00a4"
CURRENCY = "MDL"


def _as_date(value: date | DateTime) -> date:
    return value.date() if isinstance(value, DateTime) else value


def _local_instant(value: DateTime) -> DateTime:
    if value.tzinfo is None:
        raise ValueError("business timestamps must be timezone-aware")
    return value.astimezone(CHISINAU)


@dataclass(frozen=True, slots=True)
class Formatters:
    """Locale-bound formatters exposed to templates as ``fmt``."""

    locale: str
    translator: Translator

    @property
    def babel_locale(self) -> str:
        return formatting_locale(self.locale)

    def date_short(self, value: date | DateTime | str | None) -> str:
        if value is None:
            return ""
        parsed = _coerce_date(value)
        return babel_format_date(parsed, format=SHORT_DATE, locale=self.babel_locale)

    def date_long(self, value: date | DateTime | str | None) -> str:
        if value is None:
            return ""
        parsed = _coerce_date(value)
        return babel_format_date(parsed, format=LONG_DATE, locale=self.babel_locale)

    def day_month(self, value: date | DateTime | str | None) -> str:
        if value is None:
            return ""
        parsed = _coerce_date(value)
        return babel_format_date(parsed, format="d MMMM", locale=self.babel_locale)

    def month_year(self, value: date | DateTime | str | None) -> str:
        if value is None:
            return ""
        parsed = _coerce_date(value)
        return babel_format_date(parsed, format=MONTH_YEAR, locale=self.babel_locale)

    def date_range(self, start: date | DateTime | str, end: date | DateTime | str) -> str:
        first = _coerce_date(start)
        last = _coerce_date(end)
        if first == last:
            return self.date_long(first)
        if first.year == last.year and first.month == last.month:
            return f"{first.day}\u2013{self._date_part(last, 'd MMMM y')}"
        if first.year == last.year:
            return f"{self._date_part(first, 'd MMMM')} \u2013 {self._date_part(last, 'd MMMM y')}"
        return f"{self.date_long(first)} \u2013 {self.date_long(last)}"

    def _date_part(self, value: date, pattern: str) -> str:
        return babel_format_date(value, format=pattern, locale=self.babel_locale)

    def datetime(self, value: DateTime | str | None) -> str:
        if value is None:
            return ""
        parsed = _coerce_datetime(value)
        return babel_format_datetime(
            _local_instant(parsed), format=DATETIME, locale=self.babel_locale
        )

    def decimal(self, value: Decimal | int | float | None) -> str:
        if value is None:
            return ""
        return format_decimal(
            Decimal(str(value)),
            locale=self.babel_locale,
            decimal_quantization=False,
        )

    def money(self, value: Decimal | int | float | None, currency: str = CURRENCY) -> str:
        if value is None:
            return ""
        return format_currency(
            Decimal(str(value)),
            currency,
            format=MONEY_FORMAT,
            locale=self.babel_locale,
        )

    def percent(self, value: Decimal | int | float | None) -> str:
        if value is None:
            return ""
        return format_percent(float(value), locale=self.babel_locale)

    def days(self, count: Decimal | int | float, unit: str = "calendar_days") -> str:
        key = f"units.{unit}"
        return self.translator.t(key, n=float(count))

    def ago_iso(self, value: DateTime | str) -> str:
        parsed = _coerce_datetime(value)
        return _local_instant(parsed).isoformat()


def _coerce_date(value: date | DateTime | str) -> date:
    if isinstance(value, DateTime):
        return _local_instant(value).date()
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(value)
    except ValueError:
        parsed = DateTime.fromisoformat(value.replace("Z", "+00:00"))
        return _local_instant(parsed).date()


def _coerce_datetime(value: DateTime | str) -> DateTime:
    if isinstance(value, DateTime):
        return value
    return DateTime.fromisoformat(value.replace("Z", "+00:00"))


def formatters(locale: str, translator: Translator) -> Formatters:
    return Formatters(locale=locale, translator=translator)


__all__ = [
    "BUSINESS_TIMEZONE",
    "CHISINAU",
    "Formatters",
    "formatters",
]
