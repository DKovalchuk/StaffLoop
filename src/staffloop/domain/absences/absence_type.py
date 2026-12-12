"""Absence type configuration.

Statutory types are code-owned; only policy parameters and translations are editable. The
presets mirror ``SPEC/03_POLICIES.yaml`` absence types and are loaded into the demo seed.
``time_off`` is policy-only and must never be presented as a statutory entitlement.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from decimal import Decimal
from enum import StrEnum
from types import MappingProxyType
from typing import Any

from staffloop.domain.shared.errors import InvariantViolation


class AbsenceCode(StrEnum):
    ANNUAL = "annual"
    SICK = "sick"
    UNPAID = "unpaid"
    MATERNITY = "maternity"
    PARENTAL_PAID = "parental_paid"
    PARENTAL_UNPAID = "parental_unpaid"
    TIME_OFF = "time_off"


class AbsenceUnit(StrEnum):
    CALENDAR_DAYS = "calendar_days"
    WORKING_DAYS = "working_days"
    HOURS = "hours"


@dataclass(frozen=True, slots=True, kw_only=True)
class AbsenceType:
    """One canonical absence type and its legal/policy switches."""

    code: AbsenceCode
    unit: AbsenceUnit
    requires_approval: bool
    requires_documents: bool
    document_gate: bool
    coverage_alert: bool
    paid: bool
    statutory: bool
    policy_only: bool
    max_days_per_year: Decimal | None = None
    max_days_per_request: Decimal | None = None
    min_split_part_days: Decimal | None = None
    legal_basis: str | None = None
    source_ref: str | None = None
    document_kind: str | None = None
    payment_config: dict[str, Any] = field(default_factory=dict, compare=False)
    variants: dict[str, Any] = field(default_factory=dict, compare=False)
    verify: bool = False
    pending_reform: bool = False
    is_active: bool = True

    def __post_init__(self) -> None:
        if self.policy_only and self.code is not AbsenceCode.TIME_OFF:
            raise InvariantViolation("absence.policy_only.not_time_off")
        if self.code is AbsenceCode.TIME_OFF and not self.policy_only:
            raise InvariantViolation("absence.time_off.policy_only_required")
        if self.statutory is self.policy_only:
            raise InvariantViolation("absence.statutory.policy_only_conflict")
        if self.code is AbsenceCode.SICK and self.requires_approval:
            raise InvariantViolation("absence.sick.approval_forbidden")
        if self.code is not AbsenceCode.SICK and not self.requires_approval:
            raise InvariantViolation("absence.approval.required")
        if self.document_gate and not self.requires_documents:
            raise InvariantViolation("absence.document_gate.requires_documents")
        if self.document_kind is not None and not self.requires_documents:
            raise InvariantViolation("absence.document_kind.requires_documents")
        if self.statutory and (not self.legal_basis or not self.source_ref):
            raise InvariantViolation("absence.statutory.legal_source_required")
        if self.policy_only and (self.legal_basis is not None or self.source_ref is not None):
            raise InvariantViolation("absence.policy_only.legal_citation_forbidden")
        for value, field_name in (
            (self.max_days_per_year, "max_days_per_year"),
            (self.max_days_per_request, "max_days_per_request"),
            (self.min_split_part_days, "min_split_part_days"),
        ):
            if value is not None and value <= 0:
                raise InvariantViolation(
                    "absence.limit.invalid", details={"field": field_name, "value": str(value)}
                )
        object.__setattr__(self, "variants", dict(self.variants))
        object.__setattr__(self, "payment_config", dict(self.payment_config))

    def with_active(self, active: bool) -> AbsenceType:
        """Return a copy with a different active flag (used by tests/admin reads)."""
        return replace(self, is_active=active)


def _annual() -> AbsenceType:
    return AbsenceType(
        code=AbsenceCode.ANNUAL,
        unit=AbsenceUnit.CALENDAR_DAYS,
        requires_approval=True,
        requires_documents=False,
        document_gate=False,
        coverage_alert=False,
        paid=True,
        statutory=True,
        policy_only=False,
        min_split_part_days=Decimal("14"),
        legal_basis="Codul muncii art. 113(1), 115(1), 115(5), 115(6)",
        source_ref="SPEC/03_POLICIES.yaml#absence_types.annual",
        variants={
            "entitlement_days": 28,
            "prorate_by_fte": False,
            "holidays_excluded": True,
            "first_year_after_months": 6,
            "grant_by_order": True,
            "pending_reform_2028": {
                "entitlement": 22,
                "unit": "working_days",
                "effective_from": "2028-01-01",
            },
        },
        pending_reform=True,
    )


def _sick() -> AbsenceType:
    return AbsenceType(
        code=AbsenceCode.SICK,
        unit=AbsenceUnit.CALENDAR_DAYS,
        requires_approval=False,
        requires_documents=True,
        document_gate=True,
        coverage_alert=True,
        paid=True,
        statutory=True,
        policy_only=False,
        legal_basis="Sick pay rules and CNAS FAQ; the brief identifies no Codul muncii article for the split",
        source_ref="SPEC/03_POLICIES.yaml#sick_flow",
        document_kind="medical_certificate",
        payment_config={
            "employer_first_calendar_days_per_episode": 5,
            "employer_max_calendar_days_per_year": 15,
            "payer_after_cap": "CNAS",
            "certificate_required": True,
            "certificate_due_days": None,
        },
        variants={},
        verify=True,
    )


def _unpaid() -> AbsenceType:
    return AbsenceType(
        code=AbsenceCode.UNPAID,
        unit=AbsenceUnit.CALENDAR_DAYS,
        requires_approval=True,
        requires_documents=False,
        document_gate=False,
        coverage_alert=False,
        paid=False,
        statutory=True,
        policy_only=False,
        max_days_per_year=Decimal("120"),
        legal_basis="Codul muncii art. 120",
        source_ref="SPEC/03_POLICIES.yaml#absence_types.unpaid",
        variants={"consent_required": True, "parental_guarantee_days_per_year": 14},
    )


def _maternity() -> AbsenceType:
    return AbsenceType(
        code=AbsenceCode.MATERNITY,
        unit=AbsenceUnit.CALENDAR_DAYS,
        requires_approval=True,
        requires_documents=True,
        document_gate=True,
        coverage_alert=True,
        paid=True,
        statutory=True,
        policy_only=False,
        max_days_per_year=Decimal("182"),
        legal_basis="Codul muncii art. 124, art. 126",
        source_ref="SPEC/03_POLICIES.yaml#absence_types.maternity",
        document_kind="medical_certificate",
        verify=True,
        variants={
            "default_days": 126,
            "prenatal_days": 70,
            "postnatal_days": 56,
            "complicated_or_twins_days": 140,
            "multiple_or_three_plus_fetuses_days": 182,
            "return_notice_working_days": 15,
        },
    )


def _parental_paid() -> AbsenceType:
    return AbsenceType(
        code=AbsenceCode.PARENTAL_PAID,
        unit=AbsenceUnit.CALENDAR_DAYS,
        requires_approval=True,
        requires_documents=True,
        document_gate=True,
        coverage_alert=True,
        paid=True,
        statutory=True,
        policy_only=False,
        legal_basis="Codul muncii art. 124, art. 126",
        source_ref="SPEC/03_POLICIES.yaml#absence_types.parental_paid",
        document_kind="birth_certificate",
        verify=True,
        variants={"max_child_age_months": 36, "return_notice_working_days": 15},
    )


def _parental_unpaid() -> AbsenceType:
    return AbsenceType(
        code=AbsenceCode.PARENTAL_UNPAID,
        unit=AbsenceUnit.CALENDAR_DAYS,
        requires_approval=True,
        requires_documents=True,
        document_gate=True,
        coverage_alert=True,
        paid=False,
        statutory=True,
        policy_only=False,
        legal_basis="Codul muncii art. 124, art. 126",
        source_ref="SPEC/03_POLICIES.yaml#absence_types.parental_unpaid",
        document_kind="birth_certificate",
        verify=True,
        variants={
            "min_child_age_months": 36,
            "max_child_age_months": 48,
            "return_notice_working_days": 15,
        },
    )


def _time_off() -> AbsenceType:
    return AbsenceType(
        code=AbsenceCode.TIME_OFF,
        unit=AbsenceUnit.HOURS,
        requires_approval=True,
        requires_documents=False,
        document_gate=False,
        coverage_alert=False,
        paid=True,
        statutory=False,
        policy_only=True,
        variants={"quota_hours_per_year": 16, "auto_approve_max_hours": 8},
    )


ABSENCE_TYPES: dict[AbsenceCode, AbsenceType] = {
    AbsenceCode.ANNUAL: _annual(),
    AbsenceCode.SICK: _sick(),
    AbsenceCode.UNPAID: _unpaid(),
    AbsenceCode.MATERNITY: _maternity(),
    AbsenceCode.PARENTAL_PAID: _parental_paid(),
    AbsenceCode.PARENTAL_UNPAID: _parental_unpaid(),
    AbsenceCode.TIME_OFF: _time_off(),
}

# Keep mappings immutable by convention for callers that only read presets.
ABSENCE_TYPES_PROXY = MappingProxyType(ABSENCE_TYPES)
