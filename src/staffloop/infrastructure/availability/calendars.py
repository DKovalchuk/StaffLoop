"""Holiday-calendar adapter: ``config/calendars/md-<year>.yaml`` -> ``HolidayCalendar``.

The calendar file is configuration with legal sources, not code. Only the dates are read
here; the legal notes stay in the file. A missing year is a hard failure, never an empty
calendar: an empty calendar would silently schedule interviews on public holidays.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Any
from uuid import NAMESPACE_URL, uuid5

import yaml

from staffloop.domain.availability.calendar import HolidayCalendar, Transfer
from staffloop.domain.shared.errors import InvariantViolation

CONFIG_DIR = Path(__file__).resolve().parents[4] / "config" / "calendars"


def _calendar_path(year: int) -> Path:
    candidates = (
        CONFIG_DIR / f"md-{year}.yaml",
        Path.cwd() / "config" / "calendars" / f"md-{year}.yaml",
    )
    for candidate in candidates:
        if candidate.exists():
            return candidate
    raise InvariantViolation("calendar.config.missing", details={"year": year})


def load_holiday_calendar(year: int) -> HolidayCalendar:
    """Load one country-year calendar from the committed configuration."""
    path = _calendar_path(year)
    try:
        raw: Any = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as error:
        raise InvariantViolation("calendar.config.invalid", details={"file": path.name}) from error
    if not isinstance(raw, dict) or not isinstance(raw.get("calendar"), dict):
        raise InvariantViolation("calendar.config.invalid", details={"file": path.name})
    meta = raw["calendar"]
    if int(meta.get("year", 0)) != year:
        raise InvariantViolation(
            "calendar.config.year_mismatch", details={"file": path.name, "year": year}
        )
    holidays = raw.get("holidays") or ()
    fixed: set[date] = set()
    for item in holidays:
        if not isinstance(item, dict) or item.get("working_day", True):
            continue
        raw_date = item.get("date")
        if raw_date is None:
            continue
        parsed = date.fromisoformat(str(raw_date))
        if parsed.year != year:
            raise InvariantViolation(
                "calendar.config.year_mismatch", details={"date": parsed.isoformat()}
            )
        fixed.add(parsed)
    transfers: list[Transfer] = []
    override_block = raw.get("transfers") or {}
    for item in override_block.get("overrides") or ():
        if not isinstance(item, dict) or not item.get("from_date") or not item.get("to_date"):
            continue
        transfers.append(
            Transfer(
                moved_from=date.fromisoformat(str(item["from_date"])),
                moved_to=date.fromisoformat(str(item["to_date"])),
            )
        )
    return HolidayCalendar(
        id=uuid5(NAMESPACE_URL, f"staffloop:calendar:{meta.get('id', f'md-{year}')}"),
        country_code=str(meta.get("country_code", "MD")),
        year=year,
        version=str(meta.get("version", "1")),
        fixed_dates=frozenset(fixed),
        transfers=tuple(transfers),
        is_partial=True,
    )
