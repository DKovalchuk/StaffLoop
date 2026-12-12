"""Every v1 rule has a matched-path behavioural test (SPEC/15 §5.4)."""

from __future__ import annotations

from dataclasses import replace
from decimal import Decimal

import pytest

from staffloop.domain.policy.outcomes import Outcome
from tests.support.policy_fixtures import V1, evaluate, snapshot
from tests.support.policy_fixtures import chain as _chain

pytestmark = pytest.mark.unit

CASES: dict[str, tuple[dict[str, object], Outcome, str, str]] = {
    "sick_documents": (
        {
            "request.absence_type": "sick",
            "request.charged_amount": Decimal("7"),
            "request.calendar_days": Decimal("7"),
            "document.required": True,
            "document.present": False,
        },
        Outcome.NEEDS_DOCUMENTS,
        "needs_doc",
        "DOCUMENTS_REQUIRED",
    ),
    "sick_record": (
        {
            "request.absence_type": "sick",
            "request.charged_amount": Decimal("7"),
            "request.calendar_days": Decimal("7"),
            "document.required": True,
            "document.present": True,
        },
        Outcome.RECORD_ONLY,
        "recorded",
        "SICK_NO_APPROVAL",
    ),
    "annual_first_year": (
        {"annual.first_year_eligible": False},
        Outcome.REJECT,
        "rejected",
        "FIRST_YEAR_NOT_ELIGIBLE",
    ),
    "annual_split_part": (
        {"annual.split_plan_valid": False},
        Outcome.REJECT,
        "rejected",
        "SPLIT_PART_MIN_14",
    ),
    "unpaid_over_limit": (
        {
            "request.absence_type": "unpaid",
            "request.charged_amount": Decimal("130"),
            "request.calendar_days": Decimal("130"),
        },
        Outcome.REJECT,
        "rejected",
        "UNPAID_LIMIT_EXCEEDED",
    ),
    "maternity_documents": (
        {
            "request.absence_type": "maternity",
            "document.required": True,
            "document.present": False,
        },
        Outcome.NEEDS_DOCUMENTS,
        "needs_doc",
        "DOCUMENTS_REQUIRED",
    ),
    "parental_documents": (
        {
            "request.absence_type": "parental_paid",
            "document.required": True,
            "document.present": False,
        },
        Outcome.NEEDS_DOCUMENTS,
        "needs_doc",
        "DOCUMENTS_REQUIRED",
    ),
    "maternity_entitlement": (
        {
            "request.absence_type": "maternity",
            "maternity.within_entitlement": False,
        },
        Outcome.REJECT,
        "rejected",
        "MATERNITY_EXCEEDS_ENTITLEMENT",
    ),
    "maternity_route": (
        {"request.absence_type": "maternity"},
        Outcome.REQUIRE_DIRECTOR,
        "pending_director",
        "MATERNITY_ORDER",
    ),
    "parental_age_limit": (
        {
            "request.absence_type": "parental_paid",
            "parental.within_age_limit": False,
        },
        Outcome.REJECT,
        "rejected",
        "PARENTAL_AGE_LIMIT",
    ),
    "parental_route": (
        {"request.absence_type": "parental_paid"},
        Outcome.REQUIRE_DIRECTOR,
        "pending_director",
        "PARENTAL_ORDER",
    ),
    "unpaid_parental_guarantee": (
        {
            "request.absence_type": "unpaid",
            "request.charged_amount": Decimal("10"),
            "request.calendar_days": Decimal("10"),
            "unpaid.parental_guarantee_applies": True,
        },
        Outcome.REQUIRE_MANAGER,
        "pending_manager",
        "UNPAID_PARENTAL_GUARANTEE",
    ),
    "unpaid_director": (
        {
            "request.absence_type": "unpaid",
            "request.charged_amount": Decimal("20"),
            "request.calendar_days": Decimal("20"),
        },
        Outcome.REQUIRE_DIRECTOR,
        "pending_director",
        "UNPAID_LONG",
    ),
    "unpaid_manager": (
        {
            "request.absence_type": "unpaid",
            "request.charged_amount": Decimal("5"),
            "request.calendar_days": Decimal("5"),
        },
        Outcome.REQUIRE_MANAGER,
        "pending_manager",
        "UNPAID_CONSENT",
    ),
    "balance": (
        {"balance.covers_request": False},
        Outcome.REJECT,
        "rejected",
        "BALANCE_INSUFFICIENT",
    ),
    "conflict_blackout": (
        {"blackout.active": True},
        Outcome.REQUIRE_MANAGER,
        "pending_manager",
        "BLACKOUT_CONFLICT",
    ),
    "conflict_coverage": (
        {"coverage.ok": False},
        Outcome.REQUIRE_MANAGER,
        "pending_manager",
        "COVERAGE_CONFLICT",
    ),
    "conflict_notice": (
        {"notice.satisfied": False},
        Outcome.REQUIRE_MANAGER,
        "pending_manager",
        "NOTICE_SHORTFALL",
    ),
    "conflict_schedule": (
        {"schedule.compatible": False},
        Outcome.REQUIRE_MANAGER,
        "pending_manager",
        "SCHEDULE_CONFLICT",
    ),
    "retroactive": (
        {"request.is_retroactive": True},
        Outcome.REQUIRE_MANAGER,
        "pending_manager",
        "RETROACTIVE_REQUEST",
    ),
    "annual_auto": (
        {},
        Outcome.AUTO_APPROVE,
        "auto_approved",
        "AUTO_APPROVED_ANNUAL",
    ),
    "annual_manager": (
        {
            "request.charged_amount": Decimal("4"),
            "request.calendar_days": Decimal("4"),
        },
        Outcome.REQUIRE_MANAGER,
        "pending_manager",
        "ANNUAL_REQUIRES_MANAGER",
    ),
    "time_off_auto": (
        {
            "request.absence_type": "time_off",
            "request.charged_amount": Decimal("4"),
            "request.charged_unit": "hours",
            "request.hours": Decimal("4"),
            "balance.unit": "hours",
        },
        Outcome.AUTO_APPROVE,
        "auto_approved",
        "AUTO_APPROVED_TIME_OFF",
    ),
    "time_off_manager": (
        {
            "request.absence_type": "time_off",
            "request.charged_amount": Decimal("10"),
            "request.charged_unit": "hours",
            "request.hours": Decimal("10"),
            "balance.unit": "hours",
        },
        Outcome.REQUIRE_MANAGER,
        "pending_manager",
        "TIME_OFF_REQUIRES_MANAGER",
    ),
}


@pytest.mark.parametrize(
    ("rule_id", "overrides", "outcome", "status", "reason"),
    [(rule_id, *case) for rule_id, case in CASES.items()],
)
def test_every_catalogue_rule_matches_its_expected_outcome(
    rule_id: str,
    overrides: dict[str, object],
    outcome: Outcome,
    status: str,
    reason: str,
) -> None:
    trace = evaluate(
        snapshot=snapshot(**overrides),
        chain=_chain(employee_ids=("EMP-0004", "EMP-0001")),
    )

    assert trace.matched_rule_id == f"leave_approval@1:{rule_id}"
    assert trace.outcome is outcome
    assert trace.request_status.value == status
    assert trace.reason_code == reason


def test_the_table_covers_every_rule() -> None:
    catalogue_ids = {rule.id for rule in V1.rules}
    assert catalogue_ids - set(CASES) == {"fallback"}
    assert set(CASES) - catalogue_ids == set()


def test_the_fallback_matches_when_every_earlier_rule_is_removed() -> None:
    fallback_only = replace(
        V1,
        rules=(replace(V1.fallback, alternatives_when=None),),
        facts_used=("request.absence_type",),
        explanation_facts=(),
        content_hash="",
    )

    trace = evaluate(document=fallback_only)

    assert trace.matched_rule_id == "leave_approval@1:fallback"
    assert trace.outcome is Outcome.REQUIRE_MANAGER
    assert trace.reason_code == "FALLBACK_MANAGER"
    assert trace.request_status.value == "pending_manager"


def test_each_outcome_maps_to_the_canonical_required_role() -> None:
    checks: list[tuple[dict[str, object], str]] = [
        ({}, "none"),
        ({"coverage.ok": False}, "manager"),
        ({"request.absence_type": "maternity"}, "director"),
    ]
    for overrides, required_role in checks:
        trace = evaluate(
            snapshot=snapshot(**overrides),
            chain=_chain(employee_ids=("EMP-0004", "EMP-0001")),
        )
        assert trace.required_role == required_role
