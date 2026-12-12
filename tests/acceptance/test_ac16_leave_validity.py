"""AC-16 acceptance: leave validity and the first-year accrual gate.

The scenarios bind the AC-16 Gherkin to the validity/accrual domain services. T14/T16 rebind them
to the request API when T05/T06 land; the boundary moves, the assertions do not.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from staffloop.domain.absences.absence_type import ABSENCE_TYPES, AbsenceCode
from staffloop.domain.absences.accrual import AnnualAccrualRule, calculate_annual_accrual
from staffloop.domain.absences.validity import (
    LeaveRequestFacts,
    LeaveValidityPolicy,
    MaternityClassification,
)

pytestmark = pytest.mark.acceptance

POLICY = LeaveValidityPolicy()


def _facts(
    code: AbsenceCode,
    *,
    hire_date: date = date(2026, 1, 15),
    starts_on: date = date(2026, 7, 15),
    requested_days: Decimal = Decimal("10"),
    **overrides: object,
) -> LeaveRequestFacts:
    values: dict[str, object] = {
        "absence_type": ABSENCE_TYPES[code],
        "hire_date": hire_date,
        "starts_on": starts_on,
        "requested_days": requested_days,
        "balance_available": Decimal("28"),
    }
    values.update(overrides)
    return LeaveRequestFacts(**values)  # type: ignore[arg-type]


def test_ac16_annual_leave_before_six_months_is_rejected_and_balance_affecting() -> None:
    decision = POLICY.validate(
        _facts(AbsenceCode.ANNUAL, starts_on=date(2026, 6, 15), requested_days=Decimal("10"))
    )

    accrual = calculate_annual_accrual(
        hire_date=date(2026, 1, 15),
        as_of=date(2026, 6, 15),
        rule=AnnualAccrualRule(entitlement_days=Decimal("28")),
    )

    assert decision.valid is False
    assert "leave.annual.first_year_six_months" in decision.reason_codes
    # Validity is a pure decision: reservation/consumption is owned by the request use case
    # (T06) and is asserted at the API boundary by T16.
    assert decision.balance_effect is True
    assert accrual.completed_months == 5
    assert accrual.first_year_eligible is False
    assert accrual.available == Decimal("0.00")


def test_ac16_annual_leave_is_available_after_six_months() -> None:
    decision = POLICY.validate(
        _facts(AbsenceCode.ANNUAL, starts_on=date(2026, 7, 15), requested_days=Decimal("10"))
    )
    accrual = calculate_annual_accrual(
        hire_date=date(2026, 1, 15),
        as_of=date(2026, 7, 15),
        rule=AnnualAccrualRule(entitlement_days=Decimal("28")),
    )

    assert decision.valid is True
    assert "leave.annual.first_year_six_months" not in decision.reason_codes
    assert accrual.completed_months == 6
    assert accrual.first_year_eligible is True
    assert accrual.available == Decimal("14.00")


def test_ac16_maternity_is_not_blocked_by_the_annual_six_month_rule() -> None:
    decision = POLICY.validate(
        _facts(
            AbsenceCode.MATERNITY,
            starts_on=date(2026, 4, 15),
            requested_days=Decimal("126"),
            document_present=True,
            maternity_classification=MaternityClassification.STANDARD,
        )
    )

    assert decision.valid is True
    assert "leave.annual.first_year_six_months" not in decision.reason_codes
    assert decision.maternity_days == 126


def test_ac16_a_split_with_a_fourteen_day_part_is_accepted() -> None:
    decision = POLICY.validate(
        _facts(
            AbsenceCode.ANNUAL,
            requested_days=Decimal("14"),
            annual_parts_days=(Decimal("14"), Decimal("14")),
        )
    )

    assert decision.valid is True


def test_ac16_a_split_with_one_short_and_one_long_part_is_accepted() -> None:
    decision = POLICY.validate(
        _facts(
            AbsenceCode.ANNUAL,
            requested_days=Decimal("15"),
            annual_parts_days=(Decimal("13"), Decimal("15")),
        )
    )

    assert decision.valid is True


def test_ac16_a_split_with_no_fourteen_day_part_is_rejected() -> None:
    decision = POLICY.validate(
        _facts(
            AbsenceCode.ANNUAL,
            requested_days=Decimal("8"),
            annual_parts_days=(Decimal("10"), Decimal("10"), Decimal("8")),
        )
    )

    assert decision.valid is False
    assert "leave.annual.split_min_14" in decision.reason_codes


def test_ac16_unpaid_leave_of_120_calendar_days_is_accepted() -> None:
    decision = POLICY.validate(
        _facts(
            AbsenceCode.UNPAID,
            requested_days=Decimal("120"),
            employer_consented=True,
            unpaid_days_this_year=Decimal("0"),
        )
    )

    assert decision.valid is True


def test_ac16_unpaid_leave_above_120_calendar_days_is_rejected() -> None:
    decision = POLICY.validate(
        _facts(
            AbsenceCode.UNPAID,
            requested_days=Decimal("121"),
            employer_consented=True,
            unpaid_days_this_year=Decimal("0"),
        )
    )

    assert decision.valid is False
    assert "leave.unpaid.max_120" in decision.reason_codes


@pytest.mark.parametrize(
    ("classification", "expected_days"),
    [
        (MaternityClassification.STANDARD, 126),
        (MaternityClassification.COMPLICATED, 140),
        (MaternityClassification.TWINS, 140),
        (MaternityClassification.MULTIPLE_3_PLUS, 182),
    ],
)
def test_ac16_maternity_duration_follows_the_clinical_classification(
    classification: MaternityClassification, expected_days: int
) -> None:
    decision = POLICY.validate(
        _facts(
            AbsenceCode.MATERNITY,
            requested_days=Decimal(expected_days),
            document_present=True,
            maternity_classification=classification,
        )
    )

    assert decision.valid is True
    assert decision.maternity_days == expected_days


def test_ac16_time_off_is_policy_only_and_has_no_statutory_accrual() -> None:
    time_off = ABSENCE_TYPES[AbsenceCode.TIME_OFF]
    decision = POLICY.validate(
        _facts(
            AbsenceCode.TIME_OFF,
            requested_days=Decimal("8"),
            balance_available=Decimal("16"),
        )
    )

    assert decision.valid is True
    assert decision.policy_only is True
    assert decision.statutory is False
    assert time_off.policy_only is True
    assert time_off.statutory is False
    assert time_off.legal_basis is None
    assert time_off.source_ref is None


def test_ac16_a_split_of_two_thirteen_day_parts_is_rejected() -> None:
    decision = POLICY.validate(
        _facts(
            AbsenceCode.ANNUAL,
            requested_days=Decimal("13"),
            annual_parts_days=(Decimal("13"), Decimal("13")),
        )
    )

    assert decision.valid is False
    assert "leave.annual.split_min_14" in decision.reason_codes


@pytest.mark.parametrize(
    ("classification", "requested_days"),
    [
        (MaternityClassification.STANDARD, 141),
        (MaternityClassification.COMPLICATED, 141),
        (MaternityClassification.TWINS, 141),
        (MaternityClassification.MULTIPLE_3_PLUS, 183),
    ],
)
def test_ac16_maternity_above_the_entitlement_is_rejected(
    classification: MaternityClassification, requested_days: int
) -> None:
    decision = POLICY.validate(
        _facts(
            AbsenceCode.MATERNITY,
            requested_days=Decimal(requested_days),
            document_present=True,
            maternity_classification=classification,
        )
    )

    assert decision.valid is False
    assert "leave.maternity.entitlement_exceeded" in decision.reason_codes
