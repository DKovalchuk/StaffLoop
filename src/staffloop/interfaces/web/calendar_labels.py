"""Locale labels for the holiday calendar (UI only; dates come from the domain)."""

from __future__ import annotations

from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml


@lru_cache(maxsize=8)
def holiday_labels(year: int, locale: str) -> dict[date, str]:
    path = Path(__file__).resolve().parents[4] / "config" / "calendars" / f"md-{year}.yaml"
    if not path.exists():
        return {}
    raw: Any = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        return {}
    labels: dict[date, str] = {}
    for item in raw.get("holidays") or []:
        if not isinstance(item, dict):
            continue
        names = item.get("names") or {}
        name = names.get(locale) if isinstance(names, dict) else None
        raw_date = item.get("date")
        if not name or not raw_date:
            continue
        try:
            parsed = date.fromisoformat(str(raw_date))
        except ValueError:
            continue
        labels.setdefault(parsed, name)
    return labels
