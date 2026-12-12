"""Shared fixtures for the availability engine tests.

The dates and schedule values mirror ``SPEC/06_SEED.yaml`` (seed version ``2.2.0``) and
``SPEC/14_AVAILABILITY.md`` §13. Only synthetic employees and organisation units appear.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from uuid import UUID

import pytest

from staffloop.domain.availability.calendar import HolidayCalendar
from staffloop.domain.availability.schedule import ScheduleKind, WorkSchedule

ORGANIZATION_ID = UUID("01000000-0000-4000-8000-000000000001")
CALENDAR_ID = UUID("09000000-0000-4000-8000-000000000001")
STD_SCHEDULE_ID = UUID("08000000-0000-4000-8000-000000000001")
ROTATION_SCHEDULE_ID = UUID("08000000-0000-4000-8000-000000000002")
HOURLY_SCHEDULE_ID = UUID("08000000-0000-4000-8000-000000000003")

W2_FIXED_HOLIDAYS_2026 = frozenset(
    {
        date(2026, 1, 1),
        date(2026, 1, 7),
        date(2026, 1, 8),
        date(2026, 3, 8),
        date(2026, 5, 1),
        date(2026, 5, 9),
        date(2026, 6, 1),
        date(2026, 8, 27),
        date(2026, 8, 31),
        date(2026, 12, 25),
    }
)


@pytest.fixture
def w2_calendar() -> HolidayCalendar:
    """The partial W2 seed calendar: fixed holidays plus computed Orthodox Easter."""
    return HolidayCalendar(
        id=CALENDAR_ID,
        country_code="MD",
        year=2026,
        version="md-2026.1",
        fixed_dates=W2_FIXED_HOLIDAYS_2026,
        is_partial=True,
    )


@pytest.fixture
def std_schedule() -> WorkSchedule:
    return WorkSchedule(
        id=STD_SCHEDULE_ID,
        code="SCH-STD-5-2",
        kind=ScheduleKind.WEEKLY,
        timezone="Europe/Chisinau",
        effective_from=date(2026, 1, 1),
        effective_to=None,
        weekly_hours=Decimal("40"),
        daily_hours=Decimal("8"),
        workdays=(1, 2, 3, 4, 5),
        break_minutes=60,
        fte=Decimal("1"),
    )


@pytest.fixture
def rotation_schedule() -> WorkSchedule:
    return WorkSchedule(
        id=ROTATION_SCHEDULE_ID,
        code="SCH-ROT-2-2",
        kind=ScheduleKind.ROTATION_2_2,
        timezone="Europe/Chisinau",
        effective_from=date(2026, 1, 1),
        effective_to=None,
        weekly_hours=Decimal("42"),
        daily_hours=Decimal("12"),
        workdays=(),
        break_minutes=60,
        fte=Decimal("1"),
        rotation_cycle_days=4,
        rotation_on_days=2,
        rotation_anchor_date=date(2026, 1, 5),
    )


@pytest.fixture
def hourly_schedule() -> WorkSchedule:
    return WorkSchedule(
        id=HOURLY_SCHEDULE_ID,
        code="SCH-PT-0-5",
        kind=ScheduleKind.HOURLY,
        timezone="Europe/Chisinau",
        effective_from=date(2026, 1, 1),
        effective_to=None,
        weekly_hours=Decimal("20"),
        daily_hours=Decimal("4"),
        workdays=(1, 2, 3, 4, 5),
        break_minutes=30,
        fte=Decimal("0.5"),
    )
