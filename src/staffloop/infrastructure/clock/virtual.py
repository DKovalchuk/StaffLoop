"""Virtual clock backed by the singleton ``demo_state`` row.

The demo freezes time so notice periods, accruals, and deadlines can be walked in seconds.
When the row is absent the clock refuses to guess; when ``clock_frozen`` is false it falls
back to the system clock.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from staffloop.core.clock import BUSINESS_TIMEZONE, SystemClock
from staffloop.domain.platform.demo import DEMO_STATE_ID
from staffloop.infrastructure.db.tables.platform import demo_state


class ClockNotSeeded(RuntimeError):
    """The demo_state row is missing; the seed has not run."""


class VirtualClock:
    """Clock that reads the frozen instant from ``demo_state``."""

    def __init__(
        self,
        session_factory: Callable[[], Session],
        timezone: ZoneInfo = BUSINESS_TIMEZONE,
    ) -> None:
        self._session_factory = session_factory
        self._timezone = timezone
        self._system = SystemClock(timezone)

    def now(self) -> datetime:
        with self._session_factory() as session:
            row = session.execute(
                select(demo_state.c.clock_instant, demo_state.c.clock_frozen).where(
                    demo_state.c.id == DEMO_STATE_ID
                )
            ).one_or_none()
        if row is None:
            raise ClockNotSeeded("demo_state row is missing; run the seed first")
        instant, frozen = row
        if not isinstance(instant, datetime) or not isinstance(frozen, bool):
            raise ClockNotSeeded("demo_state row is malformed")
        if not frozen:
            return self._system.now()
        return instant.astimezone(UTC)

    def today(self) -> date:
        return self.now().astimezone(self._timezone).date()


class DemoClock:
    """Use the virtual clock when the demo state is seeded, the system clock otherwise.

    This keeps ``create_app`` usable in unit tests (no demo_state) without hiding a missing
    seed in the running demo: the fallback only triggers ``ClockNotSeeded``.
    """

    def __init__(self, virtual: VirtualClock, fallback: SystemClock) -> None:
        self._virtual = virtual
        self._fallback = fallback

    def now(self) -> datetime:
        try:
            return self._virtual.now()
        except (ClockNotSeeded, SQLAlchemyError):
            return self._fallback.now()

    def today(self) -> date:
        return self.now().astimezone(self._fallback._timezone).date()
