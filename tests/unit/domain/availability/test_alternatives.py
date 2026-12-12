"""Alternative-window generation and deterministic ranking (SPEC/14 §9, AC-03)."""

from __future__ import annotations

from dataclasses import replace
from datetime import date
from decimal import Decimal
from uuid import UUID

import pytest

from staffloop.domain.absences.absence import AbsenceStatus
from staffloop.domain.absences.absence_type import AbsenceCode, AbsenceUnit
from staffloop.domain.availability.alternatives import (
    NO_VALID_ALTERNATIVE,
    AlternativeOptions,
    AlternativesResult,
    generate_alternatives,
)
from staffloop.domain.availability.blackout import BlackoutPeriod
from staffloop.domain.availability.intervals import AbsenceInterval
from staffloop.domain.shared.errors import InvariantViolation
from staffloop.domain.shared.value_objects import DateRange
from tests.support.alternatives_fixtures import E2, alternatives_context

pytestmark = pytest.mark.unit

BLACKOUT_ID = UUID("0e000000-0000-4000-8000-0000000000c1")


def test_the_independent_unit_vector_returns_the_three_expected_windows() -> None:
    result = generate_alternatives(alternatives_context())

    assert [item.start_on.isoformat() for item in result.items] == [
        "2026-03-23",
        "2026-03-30",
        "2026-04-06",
    ]
    assert [item.end_on.isoformat() for item in result.items] == [
        "2026-03-25",
        "2026-04-01",
        "2026-04-08",
    ]
    assert [item.distance_days for item in result.items] == [7, 14, 21]
    assert [item.rank for item in result.items] == [1, 2, 3]
    assert all(item.charged_amount == Decimal("3") for item in result.items)
    assert all(item.coverage_slack == 1 for item in result.items)
    assert all(item.shortened is False for item in result.items)
    assert result.complete is True
    assert result.reason_code is None


def test_every_alternative_starts_on_the_requested_weekday() -> None:
    result = generate_alternatives(alternatives_context())

    assert all(item.start_on.isoweekday() == 1 for item in result.items)


def test_the_ranking_is_deterministic() -> None:
    first = generate_alternatives(alternatives_context())
    second = generate_alternatives(alternatives_context())

    assert first.to_payload() == second.to_payload()
    identifiers = [item.alternative_id for item in first.items]
    assert identifiers == sorted(identifiers)


def test_a_strict_blackout_removes_the_window() -> None:
    context = alternatives_context()
    blackout = BlackoutPeriod(
        id=BLACKOUT_ID,
        org_unit_id=None,
        starts_on=date(2026, 4, 6),
        ends_on=date(2026, 4, 8),
        absence_types=frozenset({context.request.absence_type}),
        blocks_auto_approve=True,
        allows_exceptions=True,
        reason_code="BO-2026-AUDITPEAK",
    )
    result = generate_alternatives(replace(context, blackouts=(blackout,)))

    assert [item.start_on.isoformat() for item in result.items] == [
        "2026-03-23",
        "2026-03-30",
        "2026-04-27",
    ]


def test_a_candidate_that_breaks_coverage_is_not_offered() -> None:
    context = alternatives_context()
    extra_absence = AbsenceInterval(
        id=UUID("16000000-0000-4000-8000-0000000000ff"),
        employee_id=E2,
        absence_type=AbsenceCode.ANNUAL,
        period=DateRange(date(2026, 3, 23), date(2026, 3, 29)),
        unit=AbsenceUnit.CALENDAR_DAYS,
        status=AbsenceStatus.PLANNED,
    )
    result = generate_alternatives(
        replace(context, existing_absences=(*context.existing_absences, extra_absence))
    )

    assert result.items[0].start_on.isoformat() == "2026-03-30"


def test_fewer_than_three_candidates_marks_the_result_incomplete() -> None:
    result = generate_alternatives(alternatives_context(search_days=10))

    assert len(result.items) == 1
    assert result.items[0].start_on.isoformat() == "2026-03-23"
    assert result.complete is False


def test_notice_shortfall_removes_early_windows() -> None:
    result = generate_alternatives(alternatives_context(notice_days=14))

    assert result.items[0].start_on.isoformat() == "2026-03-30"
    assert all(item.distance_days >= 14 for item in result.items)


def test_balance_shortfall_produces_shortened_windows() -> None:
    result = generate_alternatives(
        alternatives_context(charged_amount=Decimal("5"), balance_available=Decimal("2"))
    )

    assert result.items
    assert all(item.charged_amount == Decimal("2") for item in result.items)
    assert all(item.shortened is True for item in result.items)
    assert all((item.end_on - item.start_on).days == 1 for item in result.items)


def test_no_eligible_employee_returns_no_alternative() -> None:
    result = generate_alternatives(alternatives_context(first_year_eligible=False))

    assert result.items == ()
    assert result.complete is False
    assert result.reason_code == NO_VALID_ALTERNATIVE


def test_an_invalid_split_plan_returns_no_alternative() -> None:
    result = generate_alternatives(alternatives_context(split_plan_valid=False))

    assert result == AlternativesResult(items=(), complete=False, reason_code=NO_VALID_ALTERNATIVE)


def test_no_coverage_requirement_means_zero_slack() -> None:
    context = replace(alternatives_context(), coverage_requirements=())
    result = generate_alternatives(context)

    assert result.items
    assert all(item.coverage_slack == 0 for item in result.items)


@pytest.mark.parametrize("max_results", [0, 4])
def test_invalid_max_results_is_rejected(max_results: int) -> None:
    with pytest.raises(InvariantViolation):
        AlternativeOptions(today=date(2026, 3, 16), max_results=max_results)


def test_an_invalid_request_range_is_rejected() -> None:
    context = alternatives_context()

    with pytest.raises(InvariantViolation):
        replace(
            context.request,
            starts_on=context.request.ends_on,
            ends_on=context.request.starts_on,
        )


def test_no_valid_alternative_payload_carries_the_reason() -> None:
    result = generate_alternatives(alternatives_context(first_year_eligible=False))

    assert result.to_payload() == {
        "policy": "same_weekday_start,strict_blackout,slack_then_distance",
        "complete": False,
        "items": [],
        "reason_code": NO_VALID_ALTERNATIVE,
    }


def test_shortened_windows_use_the_balance_shortfall_reason() -> None:
    result = generate_alternatives(
        alternatives_context(charged_amount=Decimal("5"), balance_available=Decimal("2"))
    )

    assert all(item.reason_code == "BALANCE_INSUFFICIENT" for item in result.items)
    assert all(item.to_payload()["reason_code"] == "BALANCE_INSUFFICIENT" for item in result.items)


def test_ranking_uses_slack_then_balance_then_distance() -> None:
    from staffloop.domain.availability.alternatives import (
        AlternativeWindow,
        rank_alternatives,
    )

    def window(
        identifier: str,
        *,
        start: date,
        slack: int,
        balance: Decimal,
        distance: int,
    ) -> AlternativeWindow:
        return AlternativeWindow(
            alternative_id=identifier,
            start_on=start,
            end_on=start,
            charged_amount=balance,
            charged_unit=AbsenceUnit.CALENDAR_DAYS,
            coverage_slack=slack,
            balance_impact=balance,
            distance_days=distance,
            rank=0,
            reason_code="COVERAGE_CONFLICT",
        )

    candidates = (
        window("ALT-A", start=date(2026, 3, 17), slack=0, balance=Decimal("3"), distance=1),
        window("ALT-B", start=date(2026, 3, 23), slack=2, balance=Decimal("3"), distance=7),
        window("ALT-C", start=date(2026, 3, 23), slack=2, balance=Decimal("2"), distance=7),
        window("ALT-D", start=date(2026, 3, 30), slack=2, balance=Decimal("2"), distance=14),
    )

    ranked = rank_alternatives(candidates, request_start=date(2026, 3, 16), max_results=3)

    assert [item.alternative_id for item in ranked] == ["ALT-C", "ALT-D", "ALT-B"]
    assert [item.rank for item in ranked] == [1, 2, 3]


def test_ranking_prefers_the_same_weekday_before_the_earlier_date() -> None:
    from staffloop.domain.availability.alternatives import (
        AlternativeWindow,
        rank_alternatives,
    )

    def window(identifier: str, start: date) -> AlternativeWindow:
        return AlternativeWindow(
            alternative_id=identifier,
            start_on=start,
            end_on=start,
            charged_amount=Decimal("3"),
            charged_unit=AbsenceUnit.CALENDAR_DAYS,
            coverage_slack=1,
            balance_impact=Decimal("3"),
            distance_days=1,
            rank=0,
            reason_code="COVERAGE_CONFLICT",
        )

    candidates = (
        window("ALT-SAT", date(2026, 3, 17)),
        window("ALT-MON", date(2026, 3, 23)),
    )

    ranked = rank_alternatives(candidates, request_start=date(2026, 3, 16), max_results=2)

    assert [item.alternative_id for item in ranked] == ["ALT-MON", "ALT-SAT"]
