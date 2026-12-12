"""Sick pay-split calculator (SPEC/15 section 13, §13.6 golden vectors)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from staffloop.domain.policy.sick_split import (
    SickPayer,
    calculate_sick_split,
)
from staffloop.domain.shared.errors import InvariantViolation

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    ("starts_on", "ends_on", "prior", "employer", "cnas"),
    [
        (date(2026, 3, 2), date(2026, 3, 8), {"2026": 0}, 5, 2),
        (date(2026, 5, 4), date(2026, 5, 15), {"2026": 5}, 5, 7),
        (date(2026, 7, 6), date(2026, 7, 13), {"2026": 10}, 5, 3),
        (date(2026, 9, 7), date(2026, 9, 10), {"2026": 15}, 0, 4),
        (date(2026, 10, 1), date(2026, 10, 7), {"2026": 13}, 2, 5),
        (date(2026, 10, 8), date(2026, 10, 14), {"2026": 15}, 0, 7),
        (date(2026, 12, 29), date(2027, 1, 2), {"2026": 15, "2027": 0}, 2, 3),
        (date(2026, 12, 29), date(2027, 1, 2), {"2026": 13, "2027": 0}, 4, 1),
        (date(2026, 12, 31), date(2027, 1, 4), {"2026": 15, "2027": 0}, 4, 1),
    ],
)
def test_sick_split_matches_the_golden_vectors(
    starts_on: date,
    ends_on: date,
    prior: dict[str, int],
    employer: int,
    cnas: int,
) -> None:
    split = calculate_sick_split(
        starts_on=starts_on,
        ends_on=ends_on,
        employer_days_used_by_year={int(year): amount for year, amount in prior.items()},
    )

    assert split.employer_days == Decimal(employer)
    assert split.cnas_days == Decimal(cnas)
    assert split.episode_days == Decimal((ends_on - starts_on).days + 1)
    assert split.employer_days + split.cnas_days == split.episode_days


def test_the_cross_year_episode_is_allocated_per_calendar_year() -> None:
    split = calculate_sick_split(
        starts_on=date(2026, 12, 29),
        ends_on=date(2027, 1, 2),
        employer_days_used_by_year={2026: 15, 2027: 0},
    )

    payers = [(segment.day, segment.year, segment.payer) for segment in split.segments]
    assert payers == [
        (date(2026, 12, 29), 2026, SickPayer.CNAS),
        (date(2026, 12, 30), 2026, SickPayer.CNAS),
        (date(2026, 12, 31), 2026, SickPayer.CNAS),
        (date(2027, 1, 1), 2027, SickPayer.EMPLOYER),
        (date(2027, 1, 2), 2027, SickPayer.EMPLOYER),
    ]
    assert split.used_after[2026] == Decimal("15")
    assert split.used_after[2027] == Decimal("2")


def test_five_days_with_ten_days_used_exhausts_the_cap() -> None:
    split = calculate_sick_split(
        starts_on=date(2026, 6, 1),
        ends_on=date(2026, 6, 5),
        employer_days_used_by_year={2026: 10},
    )

    assert split.employer_days == Decimal("5")
    assert split.cnas_days == Decimal("0")
    assert split.used_after[2026] == Decimal("15")


def test_six_days_with_twelve_days_used_pays_three_and_three() -> None:
    split = calculate_sick_split(
        starts_on=date(2026, 6, 1),
        ends_on=date(2026, 6, 6),
        employer_days_used_by_year={2026: 12},
    )

    assert split.employer_days == Decimal("3")
    assert split.cnas_days == Decimal("3")


def test_the_policy_fact_projection_uses_the_start_year() -> None:
    split = calculate_sick_split(
        starts_on=date(2026, 12, 29),
        ends_on=date(2027, 1, 2),
        employer_days_used_by_year={2026: 13, 2027: 0},
    )

    facts = split.facts()

    assert facts["sick.episode_days"] == Decimal("5")
    assert facts["sick.employer_days_used"] == Decimal("13")
    assert facts["sick.employer_days_used_by_year"] == {"2026": Decimal("13"), "2027": Decimal("0")}
    assert facts["sick.cap_days"] == 15
    assert facts["sick.episode_employer_days"] == Decimal("4")
    assert facts["sick.cnas_days"] == Decimal("1")


@pytest.mark.parametrize(
    ("starts_on", "ends_on"),
    [
        (date(2026, 3, 8), date(2026, 3, 2)),
    ],
)
def test_an_invalid_duration_is_rejected(starts_on: date, ends_on: date) -> None:
    with pytest.raises(InvariantViolation) as error:
        calculate_sick_split(
            starts_on=starts_on,
            ends_on=ends_on,
            employer_days_used_by_year={2026: 0},
        )

    assert error.value.code == "sick.duration.invalid"


@pytest.mark.parametrize("cap_days", [-1, True])
def test_an_invalid_cap_is_rejected(cap_days: int) -> None:
    with pytest.raises(InvariantViolation):
        calculate_sick_split(
            starts_on=date(2026, 3, 2),
            ends_on=date(2026, 3, 8),
            employer_days_used_by_year={2026: 0},
            cap_days=cap_days,
        )


@pytest.mark.parametrize("prior", [{"2026": -1}, {"2026": "many"}])
def test_invalid_prior_usage_is_rejected(prior: dict[str, object]) -> None:
    with pytest.raises(InvariantViolation):
        calculate_sick_split(
            starts_on=date(2026, 3, 2),
            ends_on=date(2026, 3, 8),
            employer_days_used_by_year=prior,  # type: ignore[arg-type]
        )


def test_a_missing_start_year_is_rejected() -> None:
    with pytest.raises(InvariantViolation) as error:
        calculate_sick_split(
            starts_on=date(2026, 12, 29),
            ends_on=date(2027, 1, 2),
            employer_days_used_by_year={2027: 0},
        )

    assert error.value.code == "sick.used_days.start_year_missing"


def test_a_missing_usage_map_is_rejected() -> None:
    with pytest.raises(InvariantViolation) as error:
        calculate_sick_split(
            starts_on=date(2026, 3, 2),
            ends_on=date(2026, 3, 8),
            employer_days_used_by_year=None,  # type: ignore[arg-type]
        )

    assert error.value.code == "sick.used_days.missing"


def test_one_day_episode_uses_one_employer_day() -> None:
    split = calculate_sick_split(
        starts_on=date(2026, 3, 2),
        ends_on=date(2026, 3, 2),
        employer_days_used_by_year={2026: 0},
    )

    assert split.episode_days == Decimal("1")
    assert split.employer_days == Decimal("1")
    assert split.cnas_days == Decimal("0")
