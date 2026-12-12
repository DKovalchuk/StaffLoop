"""Closed fact vocabulary and canonical snapshot hashing (SPEC/15 §3, §4.8, §9.4–§9.5)."""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal

import pytest

from staffloop.domain.policy.errors import PolicyValidationError
from staffloop.domain.policy.facts import (
    FACT_VOCABULARY,
    FactSnapshot,
    FactType,
    canonical_decimal,
)

pytestmark = pytest.mark.unit

GOLDEN_FACTS_HASH = "7ba88496f856f233dbb80acb9b05230ab32155896003cb3d1825dc01dcceac10"
GOLDEN_FACT_VALUES: dict[str, object] = {
    "annual.first_year_eligible": True,
    "annual.split_plan_valid": True,
    "balance.covers_request": True,
    "blackout.active": False,
    "coverage.ok": True,
    "notice.satisfied": True,
    "request.absence_type": "annual",
    "request.charged_amount": Decimal("3"),
    "request.charged_unit": "calendar_days",
    "request.is_retroactive": False,
    "schedule.compatible": True,
}


def test_golden_facts_hash_matches_spec_15_section_9_5() -> None:
    snapshot = FactSnapshot(GOLDEN_FACT_VALUES)

    assert snapshot.facts_hash == GOLDEN_FACTS_HASH
    assert len(snapshot) == 11
    assert snapshot.to_list() == [
        {
            "fact": "annual.first_year_eligible",
            "value": True,
            "type": "bool",
            "unit": None,
            "source": "computed",
        },
        {
            "fact": "annual.split_plan_valid",
            "value": True,
            "type": "bool",
            "unit": None,
            "source": "computed",
        },
        {
            "fact": "balance.covers_request",
            "value": True,
            "type": "bool",
            "unit": None,
            "source": "computed",
        },
        {
            "fact": "blackout.active",
            "value": False,
            "type": "bool",
            "unit": None,
            "source": "blackout",
        },
        {
            "fact": "coverage.ok",
            "value": True,
            "type": "bool",
            "unit": None,
            "source": "coverage",
        },
        {
            "fact": "notice.satisfied",
            "value": True,
            "type": "bool",
            "unit": None,
            "source": "computed",
        },
        {
            "fact": "request.absence_type",
            "value": "annual",
            "type": "enum",
            "unit": None,
            "source": "request",
        },
        {
            "fact": "request.charged_amount",
            "value": "3",
            "type": "decimal",
            "unit": "calendar_days",
            "source": "request",
        },
        {
            "fact": "request.charged_unit",
            "value": "calendar_days",
            "type": "enum",
            "unit": None,
            "source": "request",
        },
        {
            "fact": "request.is_retroactive",
            "value": False,
            "type": "bool",
            "unit": None,
            "source": "computed",
        },
        {
            "fact": "schedule.compatible",
            "value": True,
            "type": "bool",
            "unit": None,
            "source": "computed",
        },
    ]


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (Decimal("3.0000"), "3"),
        (Decimal("3.50"), "3.5"),
        (Decimal("14.00"), "14"),
        (Decimal("0.0000"), "0"),
        (Decimal("-0.00"), "0"),
        (Decimal("2.5"), "2.5"),
        (Decimal("-2.25"), "-2.25"),
        (Decimal("1E+2"), "100"),
    ],
)
def test_decimal_canonicalisation_has_no_trailing_zeros(value: Decimal, expected: str) -> None:
    assert canonical_decimal(value) == expected


def test_dynamic_unit_is_resolved_from_the_unit_fact() -> None:
    snapshot = FactSnapshot(
        {
            "request.charged_amount": Decimal("3"),
            "request.charged_unit": "working_days",
        }
    )

    charged = next(fact for fact in snapshot if fact.fact == "request.charged_amount")
    assert charged.unit == "working_days"
    assert charged.as_dict()["value"] == "3"


def test_a_dynamic_unit_fact_requires_its_unit_fact() -> None:
    with pytest.raises(PolicyValidationError) as error:
        FactSnapshot({"request.charged_amount": Decimal("3")})

    assert error.value.code == "policy.facts.unit_missing"


def test_an_unknown_fact_is_rejected() -> None:
    with pytest.raises(PolicyValidationError) as error:
        FactSnapshot({"unknown.fact": 1})

    assert error.value.code == "policy.facts.unknown_fact"
    assert error.value.details["fact"] == "unknown.fact"


@pytest.mark.parametrize(
    "values",
    [
        {"request.absence_type": "holiday"},
        {"coverage.ok": 1},
        {"coverage.required_staff": True},
        {"request.submitted_at": "2026-03-02T10:00:00"},
        {"request.starts_on": "2026-13-01"},
        {"document.types": "medical_certificate"},
        {"requester.fte": float("nan")},
    ],
)
def test_invalid_fact_values_are_rejected(values: dict[str, object]) -> None:
    with pytest.raises(PolicyValidationError):
        FactSnapshot(values)


def test_nullable_facts_accept_null() -> None:
    snapshot = FactSnapshot({"request.hours": None, "request.calendar_days": None})

    assert snapshot.value("request.hours") is None
    assert snapshot.value("request.calendar_days") is None


def test_dates_timestamps_and_lists_are_parsed_and_serialised() -> None:
    snapshot = FactSnapshot(
        {
            "request.starts_on": "2026-03-16",
            "request.submitted_at": "2026-03-02T10:00:00+02:00",
            "blackout.ids": ["BO-2026-AUDITPEAK"],
            "calendar.holiday_dates": ["2026-03-08"],
            "sick.employer_days_used_by_year": {"2026": Decimal("13.0")},
        }
    )

    assert snapshot.value("request.starts_on") == date(2026, 3, 16)
    submitted = snapshot.value("request.submitted_at")
    assert isinstance(submitted, datetime)
    assert submitted.utcoffset() is not None
    assert snapshot.value("blackout.ids") == ("BO-2026-AUDITPEAK",)
    assert snapshot.value("calendar.holiday_dates") == (date(2026, 3, 8),)
    by_year = snapshot.to_list()[-3:]
    assert {fact["fact"] for fact in by_year} == {
        "sick.employer_days_used_by_year",
        "request.starts_on",
        "request.submitted_at",
    }


def test_snapshot_is_sorted_and_reports_missing_facts() -> None:
    snapshot = FactSnapshot({"coverage.ok": True, "blackout.active": False})

    assert snapshot.fact_ids == ("blackout.active", "coverage.ok")
    assert snapshot.missing(["coverage.ok", "annual.split_plan_valid"]) == (
        "annual.split_plan_valid",
    )
    assert "coverage.ok" in snapshot
    assert "annual.split_plan_valid" not in snapshot


def test_snapshot_hash_is_stable_across_mapping_order() -> None:
    first = FactSnapshot(dict(GOLDEN_FACT_VALUES))
    reversed_values = dict(reversed(list(GOLDEN_FACT_VALUES.items())))
    second = FactSnapshot(reversed_values)

    assert first.canonical_json() == second.canonical_json()
    assert first.facts_hash == second.facts_hash


def test_the_vocabulary_is_closed_and_typed() -> None:
    assert "request.absence_type" in FACT_VOCABULARY
    assert FACT_VOCABULARY["request.absence_type"].type is FactType.ENUM
    assert FACT_VOCABULARY["request.absence_type"].nullable is False
    assert FACT_VOCABULARY["request.subtype"].nullable is True
    assert FACT_VOCABULARY["sick.employer_days_used_by_year"].type is FactType.OBJECT
    assert FACT_VOCABULARY["request.charged_amount"].unit == "request.charged_unit"
    assert len(FACT_VOCABULARY) >= 70


def test_a_naive_timestamp_is_rejected() -> None:
    with pytest.raises(PolicyValidationError):
        FactSnapshot(
            {
                "request.submitted_at": datetime(2026, 3, 2, 10, 0),  # noqa: DTZ001
            }
        )


def test_utc_timestamps_are_normalised_to_the_same_instant() -> None:
    snapshot = FactSnapshot({"request.submitted_at": datetime(2026, 3, 2, 8, 0, tzinfo=UTC)})

    assert snapshot.value("request.submitted_at") == datetime(2026, 3, 2, 8, 0, tzinfo=UTC)
