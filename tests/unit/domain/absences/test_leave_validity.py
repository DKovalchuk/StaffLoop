"""AC-16 eligibility rules: first year, split, unpaid cap, maternity, time off."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from staffloop.domain.absences.absence_type import ABSENCE_TYPES, AbsenceCode
from staffloop.domain.absences.validity import (
    LeaveRequestFacts,
    LeaveValidityPolicy,
    MaternityClassification,
)
from staffloop.domain.shared.errors import InvariantViolation

pytestmark = pytest.mark.unit

POLICY = LeaveValidityPolicy()


def facts(code: AbsenceCode, **overrides: object) -> LeaveRequestFacts:
    values: dict[str, object] = {
        "absence_type": ABSENCE_TYPES[code],
        "hire_date": date(2020, 1, 1),
        "starts_on": date(2026, 7, 1),
        "requested_days": Decimal("14"),
        "balance_available": Decimal("28"),
    }
    values.update(overrides)
    return LeaveRequestFacts(**values)  # type: ignore[arg-type]


def test_annual_leave_is_available_from_the_six_month_boundary() -> None:
    before = facts(
        AbsenceCode.ANNUAL,
        hire_date=date(2026, 1, 15),
        starts_on=date(2026, 7, 14),
        requested_days=Decimal("10"),
    )
    decision = POLICY.validate(before)
    assert not decision.valid
    assert "leave.annual.first_year_six_months" in decision.reason_codes
    assert decision.balance_effect

    at_boundary = facts(
        AbsenceCode.ANNUAL,
        hire_date=date(2026, 1, 15),
        starts_on=date(2026, 7, 15),
        requested_days=Decimal("10"),
    )
    assert POLICY.validate(at_boundary).valid


def test_annual_leave_rejects_a_date_before_hire() -> None:
    decision = POLICY.validate(
        facts(AbsenceCode.ANNUAL, hire_date=date(2026, 1, 15), starts_on=date(2026, 1, 14))
    )
    assert not decision.valid
    assert "leave.date.before_hire" in decision.reason_codes


def test_annual_split_requires_one_part_of_at_least_fourteen_days() -> None:
    accepted = facts(
        AbsenceCode.ANNUAL,
        requested_days=Decimal("15"),
        annual_parts_days=(Decimal("13"), Decimal("15")),
    )
    assert POLICY.validate(accepted).valid

    balanced = facts(
        AbsenceCode.ANNUAL,
        requested_days=Decimal("14"),
        annual_parts_days=(Decimal("14"), Decimal("14")),
    )
    assert POLICY.validate(balanced).valid

    rejected = facts(
        AbsenceCode.ANNUAL,
        requested_days=Decimal("8"),
        annual_parts_days=(Decimal("10"), Decimal("10"), Decimal("8")),
    )
    decision = POLICY.validate(rejected)
    assert not decision.valid
    assert "leave.annual.split_min_14" in decision.reason_codes


def test_single_annual_part_is_not_a_split() -> None:
    decision = POLICY.validate(
        facts(
            AbsenceCode.ANNUAL,
            requested_days=Decimal("10"),
            annual_parts_days=(Decimal("10"),),
        )
    )
    assert decision.valid


def test_annual_balance_must_cover_the_request() -> None:
    decision = POLICY.validate(
        facts(AbsenceCode.ANNUAL, requested_days=Decimal("10"), balance_available=Decimal("9"))
    )
    assert not decision.valid
    assert "leave.balance.insufficient" in decision.reason_codes


def test_half_fte_still_has_the_full_calendar_day_entitlement() -> None:
    decision = POLICY.validate(
        facts(
            AbsenceCode.ANNUAL,
            requested_days=Decimal("28"),
            balance_available=Decimal("28"),
            fte=Decimal("0.5"),
        )
    )
    assert decision.valid


def test_maternity_is_not_blocked_by_the_annual_six_month_rule() -> None:
    decision = POLICY.validate(
        facts(
            AbsenceCode.MATERNITY,
            hire_date=date(2026, 1, 1),
            starts_on=date(2026, 4, 1),
            requested_days=Decimal("126"),
            balance_available=None,
            document_present=True,
            maternity_classification=MaternityClassification.STANDARD,
        )
    )
    assert decision.valid
    assert decision.maternity_days == 126
    assert "leave.annual.first_year_six_months" not in decision.reason_codes


@pytest.mark.parametrize(
    ("classification", "days"),
    [
        (MaternityClassification.STANDARD, 126),
        (MaternityClassification.COMPLICATED, 140),
        (MaternityClassification.TWINS, 140),
        (MaternityClassification.MULTIPLE_3_PLUS, 182),
    ],
)
def test_maternity_duration_follows_the_classification(
    classification: MaternityClassification, days: int
) -> None:
    decision = POLICY.validate(
        facts(
            AbsenceCode.MATERNITY,
            requested_days=Decimal(days),
            balance_available=None,
            document_present=True,
            maternity_classification=classification,
        )
    )
    assert decision.valid
    assert decision.maternity_days == days


def test_maternity_above_the_classification_entitlement_is_rejected() -> None:
    decision = POLICY.validate(
        facts(
            AbsenceCode.MATERNITY,
            requested_days=Decimal("127"),
            balance_available=None,
            document_present=True,
            maternity_classification=MaternityClassification.STANDARD,
        )
    )
    assert not decision.valid
    assert "leave.maternity.entitlement_exceeded" in decision.reason_codes


def test_maternity_requires_a_certificate_and_classification() -> None:
    no_document = POLICY.validate(
        facts(
            AbsenceCode.MATERNITY,
            requested_days=Decimal("126"),
            balance_available=None,
            maternity_classification=MaternityClassification.STANDARD,
        )
    )
    assert "leave.document.required" in no_document.reason_codes

    no_classification = POLICY.validate(
        facts(
            AbsenceCode.MATERNITY,
            requested_days=Decimal("126"),
            balance_available=None,
            document_present=True,
        )
    )
    assert "leave.maternity.classification_required" in no_classification.reason_codes


def test_unpaid_leave_accepts_120_and_rejects_121() -> None:
    accepted = POLICY.validate(
        facts(
            AbsenceCode.UNPAID,
            requested_days=Decimal("120"),
            balance_available=None,
            employer_consented=True,
            unpaid_days_this_year=Decimal("0"),
        )
    )
    assert accepted.valid

    rejected = POLICY.validate(
        facts(
            AbsenceCode.UNPAID,
            requested_days=Decimal("121"),
            balance_available=None,
            employer_consented=True,
            unpaid_days_this_year=Decimal("0"),
        )
    )
    assert not rejected.valid
    assert "leave.unpaid.max_120" in rejected.reason_codes


def test_unpaid_leave_requires_employer_consent() -> None:
    decision = POLICY.validate(
        facts(
            AbsenceCode.UNPAID,
            requested_days=Decimal("10"),
            balance_available=None,
            unpaid_days_this_year=Decimal("0"),
        )
    )
    assert not decision.valid
    assert "leave.unpaid.consent_required" in decision.reason_codes


def test_time_off_is_policy_only_and_has_no_statutory_claim() -> None:
    decision = POLICY.validate(
        facts(AbsenceCode.TIME_OFF, requested_days=Decimal("4"), balance_available=Decimal("16"))
    )
    assert decision.valid
    assert decision.policy_only
    assert not decision.statutory
    assert decision.balance_effect
    assert decision.reason_codes == ()


def test_inactive_absence_type_is_rejected() -> None:
    inactive = ABSENCE_TYPES[AbsenceCode.ANNUAL].with_active(False)
    decision = POLICY.validate(facts(AbsenceCode.ANNUAL, absence_type=inactive))
    assert not decision.valid
    assert "leave.type.inactive" in decision.reason_codes


def test_sick_without_a_certificate_is_rejected_before_recording() -> None:
    decision = POLICY.validate(
        facts(
            AbsenceCode.SICK,
            requested_days=Decimal("5"),
            balance_available=None,
        )
    )
    assert not decision.valid
    assert "leave.document.required" in decision.reason_codes
    assert decision.balance_effect is False


def test_invalid_day_fte_and_schedule_facts_are_typed_errors() -> None:
    with pytest.raises(InvariantViolation):
        POLICY.validate(facts(AbsenceCode.ANNUAL, requested_days="not-a-number"))
    with pytest.raises(InvariantViolation):
        POLICY.validate(facts(AbsenceCode.ANNUAL, requested_days=Decimal("NaN")))
    with pytest.raises(InvariantViolation):
        POLICY.validate(facts(AbsenceCode.ANNUAL, requested_days=Decimal("0")))
    with pytest.raises(InvariantViolation):
        POLICY.validate(facts(AbsenceCode.ANNUAL, fte=Decimal("0")))
    with pytest.raises(InvariantViolation):
        POLICY.validate(facts(AbsenceCode.ANNUAL, schedule_kind=""))


def test_unpaid_cap_is_cumulative_per_calendar_year() -> None:
    accepted = POLICY.validate(
        facts(
            AbsenceCode.UNPAID,
            requested_days=Decimal("20"),
            balance_available=None,
            employer_consented=True,
            unpaid_days_this_year=Decimal("100"),
        )
    )
    assert accepted.valid

    rejected = POLICY.validate(
        facts(
            AbsenceCode.UNPAID,
            requested_days=Decimal("30"),
            balance_available=None,
            employer_consented=True,
            unpaid_days_this_year=Decimal("100"),
        )
    )
    assert not rejected.valid
    assert "leave.unpaid.max_120" in rejected.reason_codes


def test_time_off_checks_the_hourly_quota() -> None:
    decision = POLICY.validate(
        facts(
            AbsenceCode.TIME_OFF,
            requested_days=Decimal("20"),
            balance_available=Decimal("16"),
        )
    )
    assert not decision.valid
    assert "leave.balance.insufficient" in decision.reason_codes


def test_fte_and_schedule_kind_are_validated() -> None:
    with pytest.raises(InvariantViolation):
        POLICY.validate(facts(AbsenceCode.ANNUAL, fte=Decimal("1.51")))
    with pytest.raises(InvariantViolation):
        POLICY.validate(facts(AbsenceCode.ANNUAL, schedule_kind="monthly"))
    with pytest.raises(InvariantViolation):
        POLICY.validate(facts(AbsenceCode.UNPAID, unpaid_days_this_year=Decimal("-1")))
    assert POLICY.validate(
        facts(AbsenceCode.ANNUAL, starts_on=date(2026, 7, 1), fte=Decimal("1.5"))
    ).valid
    # SPEC/06's SCH-ROT-2-2 uses this exact seeded value.
    assert POLICY.validate(
        facts(AbsenceCode.ANNUAL, starts_on=date(2026, 7, 1), schedule_kind="rotation_2_2")
    ).valid


def test_tenure_is_checked_at_the_leave_start_not_the_submission_date() -> None:
    submitted_early = facts(
        AbsenceCode.ANNUAL,
        hire_date=date(2026, 1, 15),
        starts_on=date(2026, 7, 15),
        requested_days=Decimal("10"),
    )
    assert POLICY.validate(submitted_early).valid

    starts_too_early = facts(
        AbsenceCode.ANNUAL,
        hire_date=date(2026, 1, 15),
        starts_on=date(2026, 7, 14),
        requested_days=Decimal("10"),
    )
    assert not POLICY.validate(starts_too_early).valid


def test_missing_balance_and_unpaid_prior_fail_closed() -> None:
    annual = POLICY.validate(facts(AbsenceCode.ANNUAL, balance_available=None))
    assert not annual.valid
    assert "leave.facts.balance_missing" in annual.reason_codes

    time_off = POLICY.validate(facts(AbsenceCode.TIME_OFF, balance_available=None))
    assert not time_off.valid
    assert "leave.facts.balance_missing" in time_off.reason_codes

    unpaid = POLICY.validate(
        facts(AbsenceCode.UNPAID, requested_days=Decimal("10"), balance_available=None)
    )
    assert not unpaid.valid
    assert "leave.facts.unpaid_prior_missing" in unpaid.reason_codes


def test_first_year_months_clamp_to_the_target_month_end() -> None:
    before = facts(
        AbsenceCode.ANNUAL,
        hire_date=date(2026, 1, 31),
        starts_on=date(2026, 7, 30),
        requested_days=Decimal("10"),
    )
    boundary = facts(
        AbsenceCode.ANNUAL,
        hire_date=date(2026, 1, 31),
        starts_on=date(2026, 7, 31),
        requested_days=Decimal("10"),
    )

    assert "leave.annual.first_year_six_months" in POLICY.validate(before).reason_codes
    assert "leave.annual.first_year_six_months" not in POLICY.validate(boundary).reason_codes
