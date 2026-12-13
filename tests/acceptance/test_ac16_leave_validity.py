"""AC-16 acceptance: leave validity and the first-year accrual gate.

The API scenarios bind the AC-16 Gherkin to the request boundary (T16b): split plan, unpaid
120/121, maternity entitlement, time-off policy quota and balance consumption. The 5/6-month
accrual gate is pinned by tests/integration/test_request_workflow.py (also marked acceptance).
Pure validity/classification assertions remain at the domain boundary where the API has no
subtype field.
"""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

import pytest

from staffloop.bootstrap.seed.documents import MATERNITY_DOCUMENT_ID
from staffloop.domain.absences.absence_type import ABSENCE_TYPES, AbsenceCode
from staffloop.domain.absences.accrual import AnnualAccrualRule, calculate_annual_accrual
from staffloop.domain.absences.validity import (
    LeaveRequestFacts,
    LeaveValidityPolicy,
    MaternityClassification,
)
from tests.acceptance.request_api import (
    EMPLOYEE,
    MANAGER,
    annual_balance,
    client_for,
    grant_time_off,
    headers,
    login,
    read_trace,
    set_annual_employee,
    submit,
    time_off_balance,
)
from tests.integration.support import MigratedDb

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


@pytest.mark.parametrize(
    ("first", "second", "status", "reason"),
    [
        (14, 14, "pending_manager", None),
        (13, 15, "pending_manager", None),
        (10, 10, "rejected", "SPLIT_PART_MIN_14"),
    ],
)
def test_ac16_split_parts_are_validated_at_the_api(
    seeded: MigratedDb,
    first: int,
    second: int,
    status: str,
    reason: str | None,
) -> None:
    set_annual_employee(seeded, hire_date=date(2025, 1, 15))
    start = date(2026, 8, 10)
    with client_for(seeded) as client:
        csrf = login(client, EMPLOYEE)
        created = submit(
            client,
            csrf,
            "ac16-split-first-0001",
            start.isoformat(),
            (start + timedelta(days=first - 1)).isoformat(),
        )
        assert created.status_code == 201, created.text
        assert created.json()["request"]["status"] == "pending_manager"

        second_start = date(2026, 9, 10)
        response = submit(
            client,
            csrf,
            "ac16-split-second-0001",
            second_start.isoformat(),
            (second_start + timedelta(days=second - 1)).isoformat(),
        )
        assert response.status_code == 201, response.text
        body = response.json()
        assert body["request"]["status"] == status
        trace = read_trace(client, body["request"]["id"])
        if reason is not None:
            assert trace["explanation"] == reason
        else:
            assert trace["facts"]["annual.parts_count"] == 2
            assert trace["facts"]["annual.longest_part_days"] == str(max(first, second))
            assert trace["facts"]["annual.split_plan_valid"] is True


@pytest.mark.parametrize(
    ("end", "status", "reason"),
    [
        ("2026-06-28", "pending_director", "UNPAID_LONG"),
        ("2026-06-29", "rejected", "UNPAID_LIMIT_EXCEEDED"),
    ],
)
def test_ac16_unpaid_cap_is_enforced_at_the_api(
    seeded: MigratedDb, end: str, status: str, reason: str
) -> None:
    with client_for(seeded) as client:
        csrf = login(client, EMPLOYEE)
        response = submit(client, csrf, "ac16-unpaid-0001", "2026-03-01", end, absence="unpaid")
        assert response.status_code == 201, response.text
        body = response.json()
        trace = read_trace(client, body["request"]["id"])
        assert body["request"]["status"] == status
        assert trace["explanation"] == reason


@pytest.mark.parametrize(
    ("days", "status", "reason", "within"),
    [
        (126, "pending_director", "MATERNITY_ORDER", True),
        (127, "rejected", "MATERNITY_EXCEEDS_ENTITLEMENT", False),
    ],
)
def test_ac16_maternity_entitlement_is_checked_at_the_api(
    seeded: MigratedDb, days: int, status: str, reason: str, within: bool
) -> None:
    set_annual_employee(seeded, hire_date=date(2026, 1, 15))
    start = date(2026, 4, 15)
    with client_for(seeded) as client:
        csrf = login(client, EMPLOYEE)
        response = submit(
            client,
            csrf,
            "ac16-maternity-0001",
            start.isoformat(),
            (start + timedelta(days=days - 1)).isoformat(),
            absence="maternity",
            supporting_document_ids=[str(MATERNITY_DOCUMENT_ID)],
        )
        assert response.status_code == 201, response.text
        body = response.json()
        assert body["request"]["status"] == status
        trace = read_trace(client, body["request"]["id"])
        assert trace["explanation"] == reason
        assert trace["facts"]["maternity.entitlement_days"] == "126"
        assert trace["facts"]["maternity.within_entitlement"] is within
        assert trace["facts"]["annual.first_year_eligible"] is False


def test_ac16_time_off_is_policy_only_at_the_api(seeded: MigratedDb) -> None:
    grant_time_off(seeded, employee=5)
    with client_for(seeded) as client:
        csrf = login(client, 5)
        response = submit(
            client, csrf, "ac16-time-off-0001", "2026-08-10", "2026-08-10", absence="time_off"
        )
        assert response.status_code == 201, response.text
        body = response.json()
        assert body["request"]["status"] == "auto_approved"
        assert body["request"]["unit"] == "hours"
        assert body["request"]["hours_count"] == 8.0
        trace = read_trace(client, body["request"]["id"])
        assert trace["facts"]["request.absence_type"] == "time_off"
        assert trace["facts"]["request.hours"] == "8"
    assert time_off_balance(seeded, employee=5) == (Decimal("0.00"), Decimal("8.00"))


def test_ac16_balance_consumption_follows_manager_approval_at_the_api(
    seeded: MigratedDb,
) -> None:
    set_annual_employee(seeded, hire_date=date(2026, 1, 15))
    with client_for(seeded) as client:
        csrf = login(client, EMPLOYEE)
        created = submit(client, csrf, "ac16-balance-0001", "2026-07-20", "2026-07-23")
        assert created.status_code == 201, created.text
        body = created.json()
        assert body["request"]["status"] == "pending_manager"
        assert annual_balance(seeded) == (Decimal("4.00"), Decimal("0.00"))

        manager_csrf = login(client, MANAGER)
        decided = client.post(
            f"/api/v1/manager/requests/{body['request']['id']}/decide",
            json={
                "decision": "approve",
                "comment": "approved",
                "expected_version": body["request"]["version"],
            },
            headers=headers(manager_csrf, "ac16-balance-decide-0001"),
        )
        assert decided.status_code == 200, decided.text
        assert decided.json()["request"]["status"] == "materialized"
    assert annual_balance(seeded) == (Decimal("0.00"), Decimal("4.00"))
