"""Blackout matching (SPEC/14 §8): intersection, subtree scope, type filter, determinism."""

from __future__ import annotations

from datetime import date
from uuid import UUID

import pytest

from staffloop.domain.absences.absence_type import AbsenceCode
from staffloop.domain.availability.blackout import (
    BlackoutPeriod,
    match_blackouts,
)
from staffloop.domain.shared.errors import InvariantViolation
from staffloop.domain.shared.value_objects import DateRange

pytestmark = pytest.mark.unit

ORG = UUID("01000000-0000-4000-8000-000000000001")
DOCS = UUID("02000000-0000-4000-8000-000000000003")
FIN = UUID("02000000-0000-4000-8000-000000000004")
UNIT_PATH = (ORG, DOCS)
AUDIT = UUID("0e000000-0000-4000-8000-000000000002")
YEAR_END = UUID("0e000000-0000-4000-8000-000000000001")


def _blackout(
    blackout_id: UUID = AUDIT,
    *,
    org_unit_id: UUID | None = DOCS,
    starts_on: date = date(2026, 9, 14),
    ends_on: date = date(2026, 9, 25),
    absence_types: frozenset[AbsenceCode] = frozenset({AbsenceCode.ANNUAL}),
    blocks_auto_approve: bool = True,
    allows_exceptions: bool = True,
) -> BlackoutPeriod:
    return BlackoutPeriod(
        id=blackout_id,
        org_unit_id=org_unit_id,
        starts_on=starts_on,
        ends_on=ends_on,
        absence_types=absence_types,
        blocks_auto_approve=blocks_auto_approve,
        allows_exceptions=allows_exceptions,
        reason_code="audit_peak",
    )


def test_a_blackout_matches_an_intersecting_annual_request_on_the_boundary() -> None:
    result = match_blackouts(
        blackouts=(_blackout(),),
        period=DateRange(date(2026, 9, 25), date(2026, 9, 28)),
        absence_type=AbsenceCode.ANNUAL,
        unit_path=UNIT_PATH,
    )

    assert result.active is True
    assert result.ids == (AUDIT,)
    assert result.matches[0].id == AUDIT


def test_a_blackout_does_not_match_an_adjacent_request() -> None:
    result = match_blackouts(
        blackouts=(_blackout(),),
        period=DateRange(date(2026, 9, 26), date(2026, 9, 30)),
        absence_type=AbsenceCode.ANNUAL,
        unit_path=UNIT_PATH,
    )

    assert result.active is False
    assert result.ids == ()


def test_an_organization_wide_blackout_matches_every_subtree() -> None:
    result = match_blackouts(
        blackouts=(_blackout(org_unit_id=None),),
        period=DateRange(date(2026, 9, 15), date(2026, 9, 15)),
        absence_type=AbsenceCode.ANNUAL,
        unit_path=(ORG, FIN),
    )

    assert result.active is True


def test_a_blackout_in_another_subtree_does_not_match() -> None:
    result = match_blackouts(
        blackouts=(_blackout(),),
        period=DateRange(date(2026, 9, 15), date(2026, 9, 15)),
        absence_type=AbsenceCode.ANNUAL,
        unit_path=(ORG, FIN),
    )

    assert result.active is False


def test_the_absence_type_filter_is_exact() -> None:
    result = match_blackouts(
        blackouts=(_blackout(),),
        period=DateRange(date(2026, 9, 15), date(2026, 9, 15)),
        absence_type=AbsenceCode.SICK,
        unit_path=UNIT_PATH,
    )

    assert result.active is False


def test_matching_ids_are_sorted_and_blocking_flags_are_exposed() -> None:
    earlier = _blackout(YEAR_END, starts_on=date(2026, 9, 1), ends_on=date(2026, 9, 30))
    later = _blackout(AUDIT, starts_on=date(2026, 9, 14), ends_on=date(2026, 9, 25))

    result = match_blackouts(
        blackouts=(later, earlier),
        period=DateRange(date(2026, 9, 15), date(2026, 9, 15)),
        absence_type=AbsenceCode.ANNUAL,
        unit_path=UNIT_PATH,
    )

    assert result.active is True
    assert result.ids == (YEAR_END, AUDIT)
    assert result.blocks_auto_approve is True
    assert result.allows_exception is True
    assert [match.id for match in result.matches] == list(result.ids)


def test_a_non_blocking_blackout_is_still_a_matching_signal() -> None:
    result = match_blackouts(
        blackouts=(_blackout(blocks_auto_approve=False, allows_exceptions=False),),
        period=DateRange(date(2026, 9, 15), date(2026, 9, 15)),
        absence_type=AbsenceCode.ANNUAL,
        unit_path=UNIT_PATH,
    )

    assert result.active is True
    assert result.blocks_auto_approve is False
    assert result.allows_exception is False


def test_blackout_validation_rejects_an_inverted_window_and_unknown_type() -> None:
    with pytest.raises(InvariantViolation) as window:
        _blackout(starts_on=date(2026, 9, 26), ends_on=date(2026, 9, 25))
    assert window.value.code == "blackout.period.invalid"

    with pytest.raises(InvariantViolation) as absence_type:
        _blackout(absence_types=frozenset({"annual"}))  # type: ignore[arg-type]
    assert absence_type.value.code == "blackout.absence_type.invalid"


def test_a_blackout_with_no_absence_types_matches_nothing() -> None:
    result = match_blackouts(
        blackouts=(_blackout(absence_types=frozenset()),),
        period=DateRange(date(2026, 9, 15), date(2026, 9, 15)),
        absence_type=AbsenceCode.ANNUAL,
        unit_path=UNIT_PATH,
    )

    assert result.active is False


def test_mixed_flags_use_any_for_blocking_and_all_for_exceptions() -> None:
    blocking = _blackout(
        YEAR_END,
        starts_on=date(2026, 9, 1),
        ends_on=date(2026, 9, 30),
        blocks_auto_approve=True,
        allows_exceptions=True,
    )
    restrictive = _blackout(
        AUDIT,
        starts_on=date(2026, 9, 14),
        ends_on=date(2026, 9, 25),
        blocks_auto_approve=False,
        allows_exceptions=False,
    )

    result = match_blackouts(
        blackouts=(restrictive, blocking),
        period=DateRange(date(2026, 9, 15), date(2026, 9, 15)),
        absence_type=AbsenceCode.ANNUAL,
        unit_path=UNIT_PATH,
    )

    assert result.ids == (YEAR_END, AUDIT)
    assert result.blocks_auto_approve is True
    assert result.allows_exception is False
