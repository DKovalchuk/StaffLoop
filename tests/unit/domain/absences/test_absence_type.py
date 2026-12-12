"""Absence type configuration and canonical invariants."""

from __future__ import annotations

from decimal import Decimal

import pytest

from staffloop.domain.absences.absence_type import (
    ABSENCE_TYPES,
    AbsenceCode,
    AbsenceType,
    AbsenceUnit,
)
from staffloop.domain.shared.errors import InvariantViolation

pytestmark = pytest.mark.unit


def test_all_canonical_absence_types_have_presets() -> None:
    assert set(ABSENCE_TYPES) == set(AbsenceCode)
    assert ABSENCE_TYPES[AbsenceCode.ANNUAL].min_split_part_days == Decimal("14")
    assert ABSENCE_TYPES[AbsenceCode.UNPAID].max_days_per_year == Decimal("120")
    assert ABSENCE_TYPES[AbsenceCode.MATERNITY].max_days_per_year == Decimal("182")
    assert ABSENCE_TYPES[AbsenceCode.TIME_OFF].unit is AbsenceUnit.HOURS


def test_only_time_off_is_policy_only() -> None:
    assert ABSENCE_TYPES[AbsenceCode.TIME_OFF].policy_only
    assert not ABSENCE_TYPES[AbsenceCode.ANNUAL].policy_only
    with pytest.raises(InvariantViolation):
        AbsenceType(
            code=AbsenceCode.ANNUAL,
            unit=AbsenceUnit.CALENDAR_DAYS,
            requires_approval=True,
            requires_documents=False,
            document_gate=False,
            coverage_alert=False,
            paid=True,
            statutory=True,
            policy_only=True,
        )


def test_sick_is_record_only_and_other_types_require_approval() -> None:
    assert not ABSENCE_TYPES[AbsenceCode.SICK].requires_approval
    with pytest.raises(InvariantViolation):
        AbsenceType(
            code=AbsenceCode.SICK,
            unit=AbsenceUnit.CALENDAR_DAYS,
            requires_approval=True,
            requires_documents=True,
            document_gate=False,
            coverage_alert=True,
            paid=True,
            statutory=True,
            policy_only=False,
        )


def test_statutory_types_require_legal_basis_and_source() -> None:
    with pytest.raises(InvariantViolation):
        AbsenceType(
            code=AbsenceCode.ANNUAL,
            unit=AbsenceUnit.CALENDAR_DAYS,
            requires_approval=True,
            requires_documents=False,
            document_gate=False,
            coverage_alert=False,
            paid=True,
            statutory=True,
            policy_only=False,
        )


def test_document_gate_requires_a_document_requirement() -> None:
    with pytest.raises(InvariantViolation):
        AbsenceType(
            code=AbsenceCode.MATERNITY,
            unit=AbsenceUnit.CALENDAR_DAYS,
            requires_approval=True,
            requires_documents=False,
            document_gate=True,
            coverage_alert=True,
            paid=True,
            statutory=True,
            policy_only=False,
            legal_basis="art. 124",
            source_ref="SRC-CM-124",
        )


def test_negative_limits_are_rejected() -> None:
    with pytest.raises(InvariantViolation):
        AbsenceType(
            code=AbsenceCode.UNPAID,
            unit=AbsenceUnit.CALENDAR_DAYS,
            requires_approval=True,
            requires_documents=False,
            document_gate=False,
            coverage_alert=False,
            paid=False,
            statutory=True,
            policy_only=False,
            max_days_per_year=Decimal("-1"),
            legal_basis="art. 120",
            source_ref="SRC-CM-120",
        )


def test_time_off_must_be_policy_only() -> None:
    with pytest.raises(InvariantViolation):
        AbsenceType(
            code=AbsenceCode.TIME_OFF,
            unit=AbsenceUnit.HOURS,
            requires_approval=True,
            requires_documents=False,
            document_gate=False,
            coverage_alert=False,
            paid=True,
            statutory=False,
            policy_only=False,
        )


def test_statutory_and_policy_only_flags_cannot_match() -> None:
    with pytest.raises(InvariantViolation):
        AbsenceType(
            code=AbsenceCode.TIME_OFF,
            unit=AbsenceUnit.HOURS,
            requires_approval=True,
            requires_documents=False,
            document_gate=False,
            coverage_alert=False,
            paid=True,
            statutory=True,
            policy_only=True,
        )


def test_policy_only_type_rejects_a_legal_citation() -> None:
    with pytest.raises(InvariantViolation):
        AbsenceType(
            code=AbsenceCode.TIME_OFF,
            unit=AbsenceUnit.HOURS,
            requires_approval=True,
            requires_documents=False,
            document_gate=False,
            coverage_alert=False,
            paid=True,
            statutory=False,
            policy_only=True,
            legal_basis="art. 1",
            source_ref="SRC-1",
        )


def test_non_sick_types_require_approval() -> None:
    with pytest.raises(InvariantViolation):
        AbsenceType(
            code=AbsenceCode.ANNUAL,
            unit=AbsenceUnit.CALENDAR_DAYS,
            requires_approval=False,
            requires_documents=False,
            document_gate=False,
            coverage_alert=False,
            paid=True,
            statutory=True,
            policy_only=False,
            legal_basis="art. 113",
            source_ref="SRC-CM-113",
        )


def test_all_presets_have_the_spec_legal_metadata() -> None:
    expected_verify = {
        AbsenceCode.ANNUAL: False,
        AbsenceCode.SICK: True,
        AbsenceCode.UNPAID: False,
        AbsenceCode.MATERNITY: True,
        AbsenceCode.PARENTAL_PAID: True,
        AbsenceCode.PARENTAL_UNPAID: True,
        AbsenceCode.TIME_OFF: False,
    }
    for code, absence_type in ABSENCE_TYPES.items():
        assert absence_type.verify is expected_verify[code]
        assert absence_type.pending_reform is (code is AbsenceCode.ANNUAL)

    sick = ABSENCE_TYPES[AbsenceCode.SICK]
    assert sick.payment_config["certificate_required"] is True
    assert sick.payment_config["certificate_due_days"] is None
    assert sick.variants == {}

    annual = ABSENCE_TYPES[AbsenceCode.ANNUAL]
    assert annual.variants["grant_by_order"] is True
    assert annual.variants["pending_reform_2028"]["entitlement"] == 22

    for code in (
        AbsenceCode.MATERNITY,
        AbsenceCode.PARENTAL_PAID,
        AbsenceCode.PARENTAL_UNPAID,
    ):
        assert ABSENCE_TYPES[code].variants["return_notice_working_days"] == 15
