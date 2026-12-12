"""AC-16 leave validity rules.

This is a pure domain service: it consumes already-loaded facts and returns a decision with
stable reason codes. It never reads the database, mutates a balance, or selects a policy
version; the application layer loads the facts and records the ``DecisionTrace``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from enum import StrEnum

from staffloop.domain.absences.absence_type import AbsenceCode, AbsenceType
from staffloop.domain.shared.errors import InvariantViolation
from staffloop.domain.shared.value_objects import Fte


class MaternityClassification(StrEnum):
    """Canonical policy subtypes from SPEC/15 ``request.subtype``."""

    STANDARD = "standard"
    COMPLICATED = "complicated"
    TWINS = "twins"
    MULTIPLE_3_PLUS = "multiple_3_plus"


MATERNITY_DAYS: dict[MaternityClassification, int] = {
    MaternityClassification.STANDARD: 126,
    MaternityClassification.COMPLICATED: 140,
    MaternityClassification.TWINS: 140,
    MaternityClassification.MULTIPLE_3_PLUS: 182,
}

_MATERNITY_VARIANT_KEYS: dict[MaternityClassification, str] = {
    MaternityClassification.STANDARD: "default_days",
    MaternityClassification.COMPLICATED: "complicated_or_twins_days",
    MaternityClassification.TWINS: "complicated_or_twins_days",
    MaternityClassification.MULTIPLE_3_PLUS: "multiple_or_three_plus_fetuses_days",
}

_SCHEDULE_KINDS = frozenset({"weekly", "rotation_2_2", "hourly"})

BALANCE_AFFECTING = frozenset({AbsenceCode.ANNUAL, AbsenceCode.TIME_OFF})


def _decimal(value: object, field_name: str) -> Decimal:
    try:
        parsed = Decimal(str(value))
    except Exception as exc:  # noqa: BLE001 - convert every parse failure to a typed error
        raise InvariantViolation(
            "leave.days.invalid", details={"field": field_name, "value": str(value)}
        ) from exc
    if not parsed.is_finite():
        raise InvariantViolation("leave.days.invalid", details={"field": field_name})
    return parsed


def _months_between(start: date, on: date) -> int:
    months = (on.year - start.year) * 12 + (on.month - start.month)
    if on.day < start.day:
        months -= 1
    return months


@dataclass(frozen=True, slots=True, kw_only=True)
class LeaveRequestFacts:
    """Facts needed by AC-16, already loaded by the application layer."""

    absence_type: AbsenceType
    hire_date: date
    starts_on: date
    requested_days: Decimal
    balance_available: Decimal | None = None
    annual_parts_days: tuple[Decimal, ...] = field(default_factory=tuple)
    document_present: bool = False
    employer_consented: bool = False
    unpaid_days_this_year: Decimal | None = None
    maternity_classification: MaternityClassification | None = None
    fte: Decimal = Decimal("1")
    schedule_kind: str = "weekly"


@dataclass(frozen=True, slots=True)
class LeaveValidityDecision:
    """Pure outcome; the caller reserves balance only when ``valid`` is true."""

    valid: bool
    reason_codes: tuple[str, ...]
    statutory: bool
    policy_only: bool
    balance_effect: bool
    maternity_days: int | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class LeaveValidityPolicy:
    """Versioned thresholds from SPEC/03_POLICIES.yaml; values are injected, not read."""

    annual_first_year_months: int = 6
    annual_split_min_days: Decimal = Decimal("14")
    unpaid_max_days: Decimal = Decimal("120")

    def validate(self, facts: LeaveRequestFacts) -> LeaveValidityDecision:
        requested = _decimal(facts.requested_days, "requested_days")
        reasons: list[str] = []
        absence_type = facts.absence_type

        if requested <= 0:
            raise InvariantViolation("leave.days.not_positive")
        Fte(facts.fte)
        if facts.schedule_kind not in _SCHEDULE_KINDS:
            raise InvariantViolation(
                "leave.schedule.invalid", details={"kind": facts.schedule_kind}
            )
        unpaid_before: Decimal | None = None
        if facts.unpaid_days_this_year is not None:
            unpaid_before = _decimal(facts.unpaid_days_this_year, "unpaid_days_this_year")
            if unpaid_before < 0:
                raise InvariantViolation("leave.unpaid.previous_negative")
        if not absence_type.is_active:
            reasons.append("leave.type.inactive")
        if facts.starts_on < facts.hire_date:
            reasons.append("leave.date.before_hire")

        if absence_type.document_gate and not facts.document_present:
            reasons.append("leave.document.required")

        maternity_days: int | None = None
        if absence_type.code is AbsenceCode.ANNUAL:
            reasons.extend(self._annual_reasons(facts, requested))
        elif absence_type.code is AbsenceCode.UNPAID:
            reasons.extend(self._unpaid_reasons(facts, requested, unpaid_before))
        elif absence_type.code is AbsenceCode.MATERNITY:
            maternity_days, maternity_reasons = self._maternity_reasons(facts, requested)
            reasons.extend(maternity_reasons)

        if absence_type.code in BALANCE_AFFECTING:
            if facts.balance_available is None:
                reasons.append("leave.facts.balance_missing")
            elif requested > facts.balance_available:
                reasons.append("leave.balance.insufficient")

        return LeaveValidityDecision(
            valid=not reasons,
            reason_codes=tuple(reasons),
            statutory=absence_type.statutory,
            policy_only=absence_type.policy_only,
            balance_effect=absence_type.code in BALANCE_AFFECTING,
            maternity_days=maternity_days,
        )

    def _annual_reasons(self, facts: LeaveRequestFacts, requested: Decimal) -> list[str]:
        reasons: list[str] = []
        first_year_months = int(
            facts.absence_type.variants.get(
                "first_year_after_months", self.annual_first_year_months
            )
        )
        if _months_between(facts.hire_date, facts.starts_on) < first_year_months:
            reasons.append("leave.annual.first_year_six_months")

        parts = facts.annual_parts_days or (requested,)
        minimum = facts.absence_type.min_split_part_days or self.annual_split_min_days
        if len(parts) >= 2 and max(parts) < minimum:
            reasons.append("leave.annual.split_min_14")

        return reasons

    def _unpaid_reasons(
        self, facts: LeaveRequestFacts, requested: Decimal, prior: Decimal | None
    ) -> list[str]:
        reasons: list[str] = []
        maximum = facts.absence_type.max_days_per_year or self.unpaid_max_days
        if prior is None:
            reasons.append("leave.facts.unpaid_prior_missing")
        elif prior + requested > maximum:
            reasons.append("leave.unpaid.max_120")
        if not facts.employer_consented:
            reasons.append("leave.unpaid.consent_required")
        return reasons

    def _maternity_reasons(
        self, facts: LeaveRequestFacts, requested: Decimal
    ) -> tuple[int | None, list[str]]:
        reasons: list[str] = []
        classification = facts.maternity_classification
        if classification is None:
            reasons.append("leave.maternity.classification_required")
            return None, reasons

        variant_key = _MATERNITY_VARIANT_KEYS[classification]
        entitlement = int(
            facts.absence_type.variants.get(variant_key, MATERNITY_DAYS[classification])
        )
        if requested > entitlement:
            reasons.append("leave.maternity.entitlement_exceeded")
        return entitlement, reasons
