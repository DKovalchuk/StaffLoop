"""Sick pay-split calculator (SPEC/15 section 13, AC-14).

Tier-0 rule: one sick request is one episode. The first five calendar dates of the episode
are employer-paid while the per-calendar-year employer cap lasts; every other day is CNAS.
The cap is checked per day's calendar year, so a 29 December – 2 January episode can be
CNAS in December and employer-paid in January. No diagnosis or medical detail is represented.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from enum import StrEnum
from types import MappingProxyType
from typing import Final

from staffloop.domain.shared.errors import InvariantViolation

DEFAULT_CAP_DAYS: Final = 15
DEFAULT_PER_EPISODE_DAYS: Final = 5


class SickPayer(StrEnum):
    EMPLOYER = "employer"
    CNAS = "cnas"


@dataclass(frozen=True, slots=True)
class SickSegment:
    day: date
    year: int
    payer: SickPayer

    def to_payload(self) -> dict[str, object]:
        return {"date": self.day.isoformat(), "year": self.year, "payer": self.payer.value}


@dataclass(frozen=True, slots=True)
class SickSplit:
    starts_on: date
    ends_on: date
    cap_days: int
    episode_days: Decimal
    employer_days: Decimal
    cnas_days: Decimal
    used_before: Mapping[int, Decimal]
    used_after: Mapping[int, Decimal]
    segments: tuple[SickSegment, ...]

    def facts(self) -> dict[str, object]:
        """Fact-snapshot values for the policy engine."""
        start_year = self.starts_on.year
        return {
            "sick.episode_days": self.episode_days,
            "sick.employer_days_used": self.used_before[start_year],
            "sick.employer_days_used_by_year": {
                str(year): amount for year, amount in self.used_before.items()
            },
            "sick.cap_days": self.cap_days,
            "sick.episode_employer_days": self.employer_days,
            "sick.cnas_days": self.cnas_days,
        }


def calculate_sick_split(
    *,
    starts_on: date,
    ends_on: date,
    employer_days_used_by_year: Mapping[int, Decimal | int | str],
    cap_days: int = DEFAULT_CAP_DAYS,
    per_episode_days: int = DEFAULT_PER_EPISODE_DAYS,
) -> SickSplit:
    """Split one sick episode day by day across employer and CNAS.

    The caller must supply the employer-paid usage for at least the episode's start year;
    a missing map is not interpreted as zero usage (SPEC/15 section 13.1).
    """
    if not isinstance(starts_on, date) or not isinstance(ends_on, date):
        raise InvariantViolation("sick.dates.invalid")
    if ends_on < starts_on:
        raise InvariantViolation("sick.duration.invalid")
    if isinstance(cap_days, bool) or not isinstance(cap_days, int) or cap_days < 0:
        raise InvariantViolation("sick.cap.invalid")
    if (
        isinstance(per_episode_days, bool)
        or not isinstance(per_episode_days, int)
        or per_episode_days < 0
    ):
        raise InvariantViolation("sick.episode_limit.invalid")

    if not isinstance(employer_days_used_by_year, Mapping):
        raise InvariantViolation("sick.used_days.missing")
    used: dict[int, Decimal] = {}
    for year, amount in employer_days_used_by_year.items():
        if isinstance(year, bool) or not isinstance(year, int):
            raise InvariantViolation("sick.used_year.invalid")
        parsed = _decimal(amount)
        if parsed < 0:
            raise InvariantViolation("sick.used_days.negative")
        used[year] = parsed
    if starts_on.year not in used:
        raise InvariantViolation(
            "sick.used_days.start_year_missing",
            details={"year": starts_on.year},
        )
    before = dict(used)

    episode_days = (ends_on - starts_on).days + 1
    first_five_end = min(starts_on + timedelta(days=per_episode_days - 1), ends_on)
    segments: list[SickSegment] = []
    employer_days = Decimal("0")
    cnas_days = Decimal("0")
    day = starts_on
    while day <= ends_on:
        year = day.year
        within_first_days = day <= first_five_end
        if within_first_days and used.get(year, Decimal("0")) < cap_days:
            payer = SickPayer.EMPLOYER
            used[year] = used.get(year, Decimal("0")) + 1
            employer_days += 1
        else:
            payer = SickPayer.CNAS
            cnas_days += 1
        segments.append(SickSegment(day=day, year=year, payer=payer))
        day += timedelta(days=1)

    if employer_days + cnas_days != Decimal(episode_days):  # pragma: no cover - invariant
        raise InvariantViolation("sick.split.inconsistent")
    return SickSplit(
        starts_on=starts_on,
        ends_on=ends_on,
        cap_days=cap_days,
        episode_days=Decimal(episode_days),
        employer_days=employer_days,
        cnas_days=cnas_days,
        used_before=MappingProxyType(before),
        used_after=MappingProxyType(dict(used)),
        segments=tuple(segments),
    )


def _decimal(value: object) -> Decimal:
    if isinstance(value, bool) or not isinstance(value, (Decimal, int, str)):
        raise InvariantViolation("sick.used_days.invalid")
    try:
        parsed = Decimal(str(value))
    except Exception as error:  # noqa: BLE001 - normalize the parse failure
        raise InvariantViolation("sick.used_days.invalid") from error
    if not parsed.is_finite():
        raise InvariantViolation("sick.used_days.invalid")
    return parsed
