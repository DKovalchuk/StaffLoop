"""Clock abstraction.

Every date/time decision in the application goes through a Clock. The system clock is the
only place that reads the wall clock; tests use FixedClock, and the demo will use a virtual
clock in a later task.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from typing import Protocol
from zoneinfo import ZoneInfo

BUSINESS_TIMEZONE = ZoneInfo("Europe/Chisinau")


class Clock(Protocol):
    """Minimal clock port used by application and domain services."""

    def now(self) -> datetime:
        """Return the current instant as a timezone-aware datetime."""

    def today(self) -> date:
        """Return the current business date."""


class SystemClock:
    """Wall-clock implementation, used outside tests and the demo."""

    def __init__(self, timezone: ZoneInfo = BUSINESS_TIMEZONE) -> None:
        self._timezone = timezone

    def now(self) -> datetime:
        return datetime.now(self._timezone)

    def today(self) -> date:
        return self.now().date()


@dataclass(frozen=True)
class FixedClock:
    """Deterministic clock for tests and seeded scenarios."""

    instant: datetime

    def __post_init__(self) -> None:
        if self.instant.tzinfo is None:
            object.__setattr__(self, "instant", self.instant.replace(tzinfo=BUSINESS_TIMEZONE))

    def now(self) -> datetime:
        return self.instant

    def today(self) -> date:
        return self.instant.date()
