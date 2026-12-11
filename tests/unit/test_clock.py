"""Clock contract tests."""

from __future__ import annotations

from datetime import date, datetime
from zoneinfo import ZoneInfo

import pytest

from staffloop.core.clock import BUSINESS_TIMEZONE, FixedClock, SystemClock


@pytest.mark.unit
def test_fixed_clock_is_deterministic() -> None:
    clock = FixedClock(datetime(2026, 6, 15, 9, 0, tzinfo=BUSINESS_TIMEZONE))
    assert clock.now() == datetime(2026, 6, 15, 9, 0, tzinfo=BUSINESS_TIMEZONE)
    assert clock.today() == date(2026, 6, 15)


@pytest.mark.unit
def test_fixed_clock_attaches_business_timezone_to_naive_instant() -> None:
    clock = FixedClock(datetime(2026, 1, 2, 10, 30))
    assert clock.now().tzinfo == BUSINESS_TIMEZONE
    assert clock.today() == date(2026, 1, 2)


@pytest.mark.unit
def test_system_clock_returns_aware_business_time() -> None:
    clock = SystemClock()
    now = clock.now()
    assert now.tzinfo is not None
    assert now.utcoffset() is not None
    assert clock.today() == now.date()


@pytest.mark.unit
def test_system_clock_accepts_another_timezone() -> None:
    clock = SystemClock(ZoneInfo("UTC"))
    assert clock.now().tzinfo == ZoneInfo("UTC")
