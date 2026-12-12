"""YAML holiday-calendar adapter (authoritative config is ``config/calendars``)."""

from __future__ import annotations

from datetime import date
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

import yaml

from staffloop.domain.availability.calendar import HolidayCalendar, Transfer


def default_calendar_dir() -> Path:
    return Path(__file__).resolve().parents[4] / "config" / "calendars"


def load_calendar(year: int, directory: Path | None = None) -> HolidayCalendar | None:
    """Load the country calendar for ``year``; a missing file is a typed absence (None)."""
    root = directory or default_calendar_dir()
    path = root / f"md-{year}.yaml"
    if not path.exists():
        return None
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError(f"calendar config is not a mapping: {path}")
    holidays = raw.get("holidays") or []
    fixed = {
        _date(item["date"])
        for item in holidays
        if isinstance(item, dict) and item.get("working_day") is False
    }
    transfers_raw = raw.get("transfers") or {}
    overrides_raw = transfers_raw.get("overrides") or []
    transfers = tuple(
        Transfer(moved_from=_date(item["from_date"]), moved_to=_date(item["to_date"]))
        for item in overrides_raw
        if isinstance(item, dict)
    )
    working_overrides = frozenset(
        _date(item["from_date"])
        for item in overrides_raw
        if isinstance(item, dict) and item.get("working_day") is True
    )
    calendar_raw = raw.get("calendar") or {}
    return HolidayCalendar(
        id=uuid5(NAMESPACE_URL, f"staffloop:calendar:MD:{year}"),
        country_code="MD",
        year=year,
        version=f"md-{year}.1",
        fixed_dates=frozenset(fixed),
        transfers=transfers,
        working_day_overrides=working_overrides,
        is_partial=calendar_raw.get("status") not in {"verified", "locked"},
    )


def _date(value: object) -> date:
    if isinstance(value, date):
        return value
    return date.fromisoformat(str(value))
