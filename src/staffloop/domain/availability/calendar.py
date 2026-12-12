"""Holiday calendars, Orthodox Easter and non-working-day arithmetic.

Implements ``SPEC/14_AVAILABILITY.md`` §2.2, §4.6 and §5. The calendar is a pure value: it
consumes explicit dates, computes Easter deterministically and never reads configuration or
the clock. Authoritative holiday values come from ``config/calendars/*.yaml``; this module
only owns the mechanism and the golden-vector arithmetic.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import TYPE_CHECKING
from uuid import UUID

from staffloop.domain.shared.errors import InvariantViolation
from staffloop.domain.shared.value_objects import DateRange

if TYPE_CHECKING:
    from staffloop.domain.availability.schedule import WorkSchedule

_COUNTRY_CODE = re.compile(r"^[A-Z]{2}$")
_JULIAN_TO_GREGORIAN_DAYS = 13
_SUPPORTED_FIRST_YEAR = 1900
_SUPPORTED_LAST_YEAR = 2099


def orthodox_easter(year: int) -> date:
    """Return Orthodox Easter in the Gregorian calendar (Meeus/Anonymous Julian algorithm).

    The 13-day Julian-to-Gregorian offset is a calendar fact for 1900-2099. Outside that
    range the engine refuses to guess; it does not silently keep adding 13 days (SPEC/14 §5.2).
    """
    if not isinstance(year, int) or not _SUPPORTED_FIRST_YEAR <= year <= _SUPPORTED_LAST_YEAR:
        raise InvariantViolation("calendar.easter.unsupported", details={"year": str(year)})

    a = year % 4
    b = year % 7
    c = year % 19
    d = (19 * c + 15) % 30
    e = (2 * a + 4 * b - d + 34) % 7
    month = (d + e + 114) // 31
    day = ((d + e + 114) % 31) + 1
    julian = date(year, month, day)
    return julian + timedelta(days=_JULIAN_TO_GREGORIAN_DAYS)


def monday_after_easter(year: int) -> date:
    """Return the Monday one week after Orthodox Easter (``easter + 8`` days)."""
    return orthodox_easter(year) + timedelta(days=8)


@dataclass(frozen=True, slots=True, kw_only=True)
class Transfer:
    """An art. 111(5) rest-day transfer: the source stops being non-working, the target is."""

    moved_from: date
    moved_to: date

    def __post_init__(self) -> None:
        if not isinstance(self.moved_from, date) or not isinstance(self.moved_to, date):
            raise InvariantViolation("calendar.transfer.invalid")
        if self.moved_from == self.moved_to:
            raise InvariantViolation(
                "calendar.conflict",
                details={"date": self.moved_from.isoformat(), "reason": "transfer_identity"},
            )


@dataclass(frozen=True, slots=True, kw_only=True)
class HolidayCalendar:
    """One country-year calendar: fixed holidays, computed Easter, hram and overrides.

    ``fixed_dates`` may already contain the computed Easter dates (the seed does); the set
    union counts a date once (``duplicate_dates_count_once`` in ``config/calendars``).
    ``working_day_overrides`` wins over holidays; a date that is both a transfer target and a
    working override is invalid and raises ``calendar.conflict`` instead of being resolved
    silently (SPEC/14 §5.3).
    """

    id: UUID
    country_code: str
    year: int
    version: str
    fixed_dates: frozenset[date]
    transfers: tuple[Transfer, ...] = ()
    hram: date | None = None
    working_day_overrides: frozenset[date] = frozenset()
    is_partial: bool = False

    _easter: date = field(init=False, repr=False, compare=False)
    _monday_after_easter: date = field(init=False, repr=False, compare=False)
    _non_working_days: frozenset[date] = field(init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        if not isinstance(self.year, int) or not 2000 <= self.year <= 2099:
            raise InvariantViolation("calendar.year.invalid", details={"year": str(self.year)})
        if not isinstance(self.country_code, str) or not _COUNTRY_CODE.match(self.country_code):
            raise InvariantViolation(
                "calendar.country.invalid", details={"country_code": str(self.country_code)}
            )
        if not isinstance(self.version, str) or not self.version.strip():
            raise InvariantViolation("calendar.version.invalid")

        fixed = frozenset(self.fixed_dates)
        overrides = frozenset(self.working_day_overrides)
        transfers = tuple(self.transfers)
        days_to_check: list[date] = [*fixed, *overrides]
        if self.hram is not None:
            days_to_check.append(self.hram)
        for day in days_to_check:
            self._require_year(day)
        for transfer in transfers:
            if not isinstance(transfer, Transfer):
                raise InvariantViolation("calendar.transfer.invalid")
            self._require_year(transfer.moved_from)
            self._require_year(transfer.moved_to)

        transfer_sources = {transfer.moved_from for transfer in transfers}
        transfer_targets = {transfer.moved_to for transfer in transfers}
        if transfer_targets & overrides or transfer_sources & transfer_targets:
            raise InvariantViolation(
                "calendar.conflict",
                details={
                    "dates": sorted(day.isoformat() for day in (transfer_targets & overrides))
                    or sorted(day.isoformat() for day in transfer_sources & transfer_targets)
                },
            )
        targets_by_source: dict[date, date] = {}
        for transfer in transfers:
            previous = targets_by_source.setdefault(transfer.moved_from, transfer.moved_to)
            if previous != transfer.moved_to:
                raise InvariantViolation(
                    "calendar.conflict",
                    details={"date": transfer.moved_from.isoformat(), "reason": "two_targets"},
                )

        easter = orthodox_easter(self.year)
        non_working = set(fixed)
        non_working.update({easter, easter + timedelta(days=1)})
        non_working.add(easter + timedelta(days=8))
        if self.hram is not None:
            non_working.add(self.hram)
        for transfer in transfers:
            non_working.discard(transfer.moved_from)
            non_working.add(transfer.moved_to)
        non_working.difference_update(overrides)

        object.__setattr__(self, "fixed_dates", fixed)
        object.__setattr__(self, "transfers", transfers)
        object.__setattr__(self, "working_day_overrides", overrides)
        object.__setattr__(self, "_easter", easter)
        object.__setattr__(self, "_monday_after_easter", easter + timedelta(days=8))
        object.__setattr__(self, "_non_working_days", frozenset(non_working))

    def _require_year(self, day: object) -> None:
        if not isinstance(day, date) or day.year != self.year:
            raise InvariantViolation(
                "calendar.date.out_of_year",
                details={"date": str(day), "year": self.year},
            )

    @property
    def easter(self) -> date:
        return self._easter

    @property
    def monday_after_easter(self) -> date:
        return self._monday_after_easter

    def is_non_working(self, day: date) -> bool:
        """True for a public holiday, computed Easter day, hram or transfer target."""
        return day in self._non_working_days

    def is_working_day(self, day: date, schedule: WorkSchedule) -> bool:
        """Calendar + schedule precedence from SPEC/14 §4.6."""
        if day in self.working_day_overrides:
            return True
        if self.is_non_working(day):
            return False
        return schedule.is_scheduled_day(day)

    def guard_scope(self, period: DateRange) -> None:
        """Reject a range outside this one-year calendar instead of silently missing dates."""
        if period.starts_on.year != self.year or period.ends_on.year != self.year:
            raise InvariantViolation(
                "calendar.scope.invalid",
                details={
                    "calendar_year": self.year,
                    "starts_on": period.starts_on.isoformat(),
                    "ends_on": period.ends_on.isoformat(),
                },
            )

    def holiday_dates(self, period: DateRange) -> tuple[date, ...]:
        """Sorted non-working holiday dates inside the inclusive range.

        Ordinary weekends are not holidays here; a public holiday that falls on a weekend is
        still a holiday (for example 2026-03-08).
        """
        return tuple(day for day in period if self.is_non_working(day))
