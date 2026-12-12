"""Policy evaluation pipeline, guards, outcomes and trace (SPEC/15 §6, §7, §19.2)."""

from __future__ import annotations

from dataclasses import replace
from datetime import date, datetime
from decimal import Decimal
from typing import Any

import pytest

from staffloop.domain.policy.ast import LeafNode, Operator, parse_condition
from staffloop.domain.policy.document import PolicyRule
from staffloop.domain.policy.facts import FactSnapshot
from staffloop.domain.policy.outcomes import Outcome
from tests.support.policy_fixtures import (
    BASELINE,
    CHISINAU,
    EVALUATED_AT,
    REQUEST_ID,
    TRACE_ID,
    V1,
    V2,
)
from tests.support.policy_fixtures import chain as _chain
from tests.support.policy_fixtures import evaluate as _evaluate
from tests.support.policy_fixtures import snapshot as _snapshot

pytestmark = pytest.mark.unit


def _reasons(trace: Any) -> list[str]:
    return [rule.rule_id for rule in trace.rules_evaluated]


def test_vc01_annual_leave_is_auto_approved() -> None:
    trace = _evaluate()

    assert trace.matched_rule_id == "leave_approval@1:annual_auto"
    assert trace.outcome is Outcome.AUTO_APPROVE
    assert trace.request_status.value == "auto_approved"
    assert trace.reason_code == "AUTO_APPROVED_ANNUAL"
    assert trace.required_role == "none"
    assert trace.approver_selector.current_approver_id is None
    assert trace.approver_selector.chain == ("EMP-0004",)
    assert trace.veto.eligible is True
    assert trace.veto.state.value == "open"
    assert trace.veto.window_hours == 24
    assert trace.veto.veto_until == datetime(2026, 3, 3, 10, 0, tzinfo=CHISINAU)
    assert trace.is_self_approval is False


def test_vc02_coverage_conflict_routes_to_the_manager() -> None:
    trace = _evaluate(snapshot=_snapshot(**{"coverage.ok": False}))

    assert trace.matched_rule_id == "leave_approval@1:conflict_coverage"
    assert trace.outcome is Outcome.REQUIRE_MANAGER
    assert trace.request_status.value == "pending_manager"
    assert trace.reason_code == "COVERAGE_CONFLICT"
    assert trace.required_role == "manager"
    assert trace.approver_selector.current_approver_id == "EMP-0004"
    # Earlier rules were evaluated and recorded, including the threshold rules.
    assert "annual_first_year" in _reasons(trace)
    assert "annual_split_part" in _reasons(trace)
    assert trace.rules_evaluated[-1].matched is True
    assert trace.rules_evaluated[-1].rule_id == "conflict_coverage"


def test_vc03_sick_is_recorded_without_approval() -> None:
    trace = _evaluate(
        snapshot=_snapshot(
            **{
                "request.absence_type": "sick",
                "request.charged_amount": Decimal("7"),
                "request.calendar_days": Decimal("7"),
                "document.required": True,
                "document.present": True,
                "sick.episode_days": Decimal("7"),
                "sick.employer_days_used": Decimal("13"),
                "sick.episode_employer_days": Decimal("2"),
                "sick.cnas_days": Decimal("5"),
            }
        )
    )

    assert trace.matched_rule_id == "leave_approval@1:sick_record"
    assert trace.outcome is Outcome.RECORD_ONLY
    assert trace.request_status.value == "recorded"
    assert trace.reason_code == "SICK_NO_APPROVAL"
    assert trace.approver_selector.current_approver_id is None
    first_rule = trace.rules_evaluated[0]
    assert first_rule.rule_id == "sick_documents"
    assert first_rule.matched is False


def test_sick_without_a_certificate_needs_documents_and_creates_no_approval() -> None:
    trace = _evaluate(
        snapshot=_snapshot(
            **{
                "request.absence_type": "sick",
                "request.charged_amount": Decimal("7"),
                "request.calendar_days": Decimal("7"),
                "document.required": True,
                "document.present": False,
            }
        )
    )

    assert trace.matched_rule_id == "leave_approval@1:sick_documents"
    assert trace.outcome is Outcome.NEEDS_DOCUMENTS
    assert trace.request_status.value == "needs_doc"
    assert trace.reason_code == "DOCUMENTS_REQUIRED"
    assert trace.required_role == "none"
    assert trace.approver_selector.current_approver_id is None


def test_vc04_unpaid_leave_over_120_days_is_rejected() -> None:
    trace = _evaluate(
        snapshot=_snapshot(
            **{
                "request.absence_type": "unpaid",
                "request.charged_amount": Decimal("130"),
                "request.calendar_days": Decimal("130"),
            }
        )
    )

    assert trace.matched_rule_id == "leave_approval@1:unpaid_over_limit"
    assert trace.outcome is Outcome.REJECT
    assert trace.request_status.value == "rejected"
    assert trace.reason_code == "UNPAID_LIMIT_EXCEEDED"


def test_vc05_the_2028_fixture_uses_v2_and_skips_the_disabled_rule() -> None:
    trace = _evaluate(
        document=V2,
        evaluated_at=datetime(2028, 2, 1, 9, 0, tzinfo=CHISINAU),
        starts_on=date(2028, 2, 10),
        snapshot=_snapshot(
            **{
                "request.charged_unit": "working_days",
                "request.working_days": Decimal("3"),
                "balance.unit": "working_days",
                "annual.entitlement_days": Decimal("22"),
                "request.submitted_at": datetime(2028, 2, 1, 9, 0, tzinfo=CHISINAU),
                "policy.version": 2,
                "policy.effective_from": date(2028, 1, 1),
            }
        ),
    )

    assert trace.policy_version == 2
    assert trace.matched_rule_id == "leave_approval@2:annual_auto"
    assert trace.outcome is Outcome.AUTO_APPROVE
    split = next(rule for rule in trace.rules_evaluated if rule.rule_id == "annual_split_part")
    assert split.skipped is True
    assert split.nodes_evaluated == 0
    assert split.matched is False


def test_vc06_part_time_keeps_the_full_entitlement() -> None:
    trace = _evaluate(snapshot=_snapshot(**{"requester.fte": Decimal("0.5")}))

    assert trace.matched_rule_id == "leave_approval@1:annual_auto"
    assert trace.outcome is Outcome.AUTO_APPROVE


def test_first_match_wins_and_later_rules_are_not_evaluated() -> None:
    trace = _evaluate()

    assert trace.rules_evaluated[-1].rule_id == "annual_auto"
    assert "annual_manager" not in _reasons(trace)
    assert "fallback" not in _reasons(trace)


def test_a_missing_declared_fact_fails_closed_to_the_manager() -> None:
    values = dict(BASELINE)
    values.pop("coverage.ok")
    trace = _evaluate(snapshot=FactSnapshot(values))

    assert trace.matched_rule_id is None
    assert trace.outcome is Outcome.REQUIRE_MANAGER
    assert trace.request_status.value == "pending_manager"
    assert trace.reason_code == "EVALUATION_ERROR"
    assert trace.error is not None
    assert trace.error.code == "FACT_MISSING"
    assert trace.error.fact == "coverage.ok"
    assert trace.rules_evaluated == ()


def test_self_approval_is_rejected_by_the_sod_guard() -> None:
    trace = _evaluate(chain=_chain(is_self=True))

    assert trace.matched_rule_id is None
    assert trace.outcome is Outcome.REJECT
    assert trace.request_status.value == "rejected"
    assert trace.reason_code == "NO_NON_SELF_APPROVER"
    assert trace.error is not None
    assert trace.error.code == "NO_NON_SELF_APPROVER"
    assert trace.is_self_approval is True


def test_a_runtime_condition_error_fails_closed_and_is_recorded() -> None:
    broken_rule = PolicyRule(
        id="annual_auto",
        priority=900,
        when=LeafNode(
            fact="request.hours",
            op=Operator.GT,
            values=(Decimal("1"),),
        ),
        outcome=Outcome.AUTO_APPROVE,
        reason_code="AUTO_APPROVED_ANNUAL",
    )
    fallback = V1.fallback
    document = replace(V1, rules=(broken_rule, fallback), content_hash="")
    trace = _evaluate(document=document)

    assert trace.matched_rule_id is None
    assert trace.outcome is Outcome.REQUIRE_MANAGER
    assert trace.reason_code == "EVALUATION_ERROR"
    assert trace.error is not None
    assert trace.error.code == "POLICY.NULL_IN_COMPARISON"
    assert trace.error.fact == "request.hours"
    assert trace.error.rule_id == "annual_auto"
    assert trace.rules_evaluated[-1].rule_id == "annual_auto"
    assert trace.rules_evaluated[-1].error == "policy.null_in_comparison"


def test_the_section_9_5_golden_trace_is_reproduced() -> None:
    annual_auto = PolicyRule(
        id="annual_auto",
        priority=900,
        when=parse_condition(
            {
                "all": [
                    {"fact": "request.absence_type", "op": "eq", "value": "annual"},
                    {"fact": "request.charged_amount", "op": "lte", "value": 3},
                    {"fact": "annual.first_year_eligible", "op": "eq", "value": True},
                    {"fact": "annual.split_plan_valid", "op": "eq", "value": True},
                    {"fact": "balance.covers_request", "op": "eq", "value": True},
                    {"fact": "coverage.ok", "op": "eq", "value": True},
                    {"fact": "blackout.active", "op": "eq", "value": False},
                    {"fact": "notice.satisfied", "op": "eq", "value": True},
                    {"fact": "schedule.compatible", "op": "eq", "value": True},
                    {"fact": "request.is_retroactive", "op": "eq", "value": False},
                ]
            }
        ),
        outcome=Outcome.AUTO_APPROVE,
        reason_code="AUTO_APPROVED_ANNUAL",
    )
    facts_used = (
        "request.absence_type",
        "request.charged_amount",
        "annual.first_year_eligible",
        "annual.split_plan_valid",
        "balance.covers_request",
        "coverage.ok",
        "blackout.active",
        "notice.satisfied",
        "schedule.compatible",
        "request.is_retroactive",
    )
    fixture = replace(
        V1,
        rules=(annual_auto, V1.fallback),
        facts_used=facts_used,
        explanation_facts=(),
        content_hash="",
    )
    golden_facts = FactSnapshot(
        {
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
    )
    trace = _evaluate(document=fixture, snapshot=golden_facts)

    assert trace.to_payload() == {
        "trace_id": "11111111-1111-4111-8111-111111111111",
        "request_id": "22222222-2222-4222-8222-222222222222",
        "policy_id": "leave_approval",
        "policy_version": 1,
        "policy_effective_from": "2026-01-01",
        "evaluator_version": "policy-engine/1.0.0",
        "evaluated_at": "2026-03-02T10:00:00+02:00",
        "actor_id": "EMP-0005",
        "correlation_id": "req-2026-03-02-0001",
        "facts_snapshot": trace.facts.to_list(),
        "facts_hash": "7ba88496f856f233dbb80acb9b05230ab32155896003cb3d1825dc01dcceac10",
        "rules_evaluated": [
            {
                "rule_id": "annual_auto",
                "priority": 900,
                "matched": True,
                "nodes_evaluated": 11,
            }
        ],
        "matched_rule_id": "leave_approval@1:annual_auto",
        "outcome": "auto_approve",
        "request_status": "auto_approved",
        "reason_code": "AUTO_APPROVED_ANNUAL",
        "projections": {
            "is_self_approval": False,
            "policy_version": 1,
            "facts_snapshot_hash": "7ba88496f856f233dbb80acb9b05230ab32155896003cb3d1825dc01dcceac10",
        },
        "required_role": "none",
        "approver_selector": {
            "required_role": "none",
            "current_approver_id": None,
            "chain": ["EMP-0004"],
            "resolved_by": "direct",
            "delegation": {"active": False, "to_employee_id": None, "depth": 0},
        },
        "alternatives": {
            "policy": "same_weekday_start,strict_blackout,slack_then_distance",
            "complete": True,
            "items": [],
        },
        "error": None,
        "veto": {
            "eligible": True,
            "window_hours": 24,
            "veto_until": "2026-03-03T10:00:00+02:00",
            "state": "open",
            "vetoed_by": None,
            "reason": None,
        },
    }


def test_a_chain_containing_the_requester_is_rejected_by_the_sod_guard() -> None:
    trace = _evaluate(
        chain=_chain(employee_ids=("EMP-0005", "EMP-0004")),
    )

    assert trace.matched_rule_id is None
    assert trace.outcome is Outcome.REJECT
    assert trace.reason_code == "NO_NON_SELF_APPROVER"
    assert trace.error is not None
    assert trace.error.code == "NO_NON_SELF_APPROVER"


def test_a_balance_unit_mismatch_fails_closed_with_unit_mismatch() -> None:
    trace = _evaluate(snapshot=_snapshot(**{"balance.unit": "hours"}))

    assert trace.matched_rule_id is None
    assert trace.outcome is Outcome.REQUIRE_MANAGER
    assert trace.reason_code == "EVALUATION_ERROR"
    assert trace.error is not None
    assert trace.error.code == "UNIT_MISMATCH"
    assert trace.error.fact == "balance.unit"


def test_a_required_attachment_without_generated_alternatives_is_incomplete() -> None:
    trace = _evaluate(snapshot=_snapshot(**{"coverage.ok": False}))

    assert trace.matched_rule_id == "leave_approval@1:conflict_coverage"
    assert trace.alternatives.items == ()
    assert trace.alternatives.complete is False
    assert trace.alternatives.reason_code == "NO_VALID_ALTERNATIVE"


def test_guard_rejection_builds_a_replayable_reject_trace() -> None:
    from staffloop.domain.policy.engine import guard_rejection

    trace = guard_rejection(
        V1,
        trace_id=TRACE_ID,
        request_id=REQUEST_ID,
        actor_id="EMP-0005",
        correlation_id="req-2026-03-02-0001",
        evaluated_at=EVALUATED_AT,
        starts_on=date(2026, 3, 16),
        facts=_snapshot(),
        requester_employee_id="EMP-0005",
        code="NO_NON_SELF_APPROVER",
        message="no non-self approver",
    )
    payload = trace.to_payload()

    assert payload["matched_rule_id"] is None
    assert payload["outcome"] == "reject"
    assert payload["request_status"] == "rejected"
    assert payload["reason_code"] == "NO_NON_SELF_APPROVER"
    assert payload["approver_selector"]["chain"] == []
    assert payload["error"]["code"] == "NO_NON_SELF_APPROVER"

    from staffloop.domain.policy.replay import replay

    assert replay(payload, V1).ok is True


def test_the_requester_argument_must_match_the_frozen_fact() -> None:
    from staffloop.domain.policy.errors import PolicyValidationError

    with pytest.raises(PolicyValidationError) as error:
        _evaluate(requester_employee_id="EMP-9999")

    assert error.value.code == "policy.requester.mismatch"


def test_a_disabled_veto_policy_reports_not_eligible() -> None:
    document = replace(V1, veto=replace(V1.veto, enabled=False), content_hash="")
    trace = _evaluate(document=document)

    assert trace.veto.eligible is False
    assert trace.veto.state.value == "not_eligible"


def test_an_incomplete_attachment_keeps_its_explicit_reason() -> None:
    from staffloop.domain.policy.trace import AlternativesAttachment

    attachment = AlternativesAttachment(
        items=(), complete=False, reason_code="NO_VALID_ALTERNATIVE"
    )
    trace = _evaluate(snapshot=_snapshot(**{"coverage.ok": False}), alternatives=attachment)

    assert trace.alternatives.complete is False
    assert trace.alternatives.reason_code == "NO_VALID_ALTERNATIVE"
