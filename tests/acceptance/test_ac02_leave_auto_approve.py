"""AC-02 acceptance: leave auto-approve and the manager veto window.

The scenarios bind the AC-02 Gherkin to the policy-engine boundary: the auto outcome, the
trace evidence and the veto-window decision. Materialisation, balance reservation, the outbox
event, the notice draft and the absence reversal are owned by the request use case (T06) and
are re-asserted at the API boundary by T16.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from staffloop.domain.policy.trace import AlternativesAttachment
from staffloop.domain.policy.veto import VetoAttempt, VetoCode, VetoState, evaluate_veto
from tests.support.policy_fixtures import (
    EVALUATED_AT,
    V1,
    evaluate,
    snapshot,
)

pytestmark = pytest.mark.acceptance


def test_ac02_a_three_day_annual_request_is_auto_approved() -> None:
    trace = evaluate()

    assert trace.request_status.value == "auto_approved"
    assert trace.outcome.value == "auto_approve"
    assert trace.matched_rule_id == "leave_approval@1:annual_auto"
    assert trace.reason_code == "AUTO_APPROVED_ANNUAL"
    assert trace.policy_version == 1
    assert trace.facts.facts_hash
    assert trace.is_self_approval is False


def test_ac02_the_trace_records_policy_version_facts_and_matched_rules() -> None:
    trace = evaluate()
    payload = trace.to_payload()

    assert payload["policy_version"] == 1
    assert payload["facts_hash"] == trace.facts.facts_hash
    assert payload["rules_evaluated"][-1] == {
        "rule_id": "annual_auto",
        "priority": 900,
        "matched": True,
        "nodes_evaluated": 11,
    }
    assert payload["projections"]["is_self_approval"] is False
    assert payload["projections"]["policy_version"] == 1


def test_ac02_the_manager_veto_window_is_open_for_24_hours() -> None:
    trace = evaluate()

    assert trace.veto.eligible is True
    assert trace.veto.state is VetoState.OPEN
    assert trace.veto.window_hours == 24
    assert trace.veto.veto_until is not None
    assert (trace.veto.veto_until - EVALUATED_AT).total_seconds() == 24 * 3600


def test_ac02_a_manager_veto_inside_the_window_is_accepted() -> None:
    trace = evaluate()
    attempt = VetoAttempt(
        decided_at=EVALUATED_AT,
        now=EVALUATED_AT,
        starts_on=date(2026, 3, 16),
        status=trace.request_status.value,
        actor_employee_id="EMP-0004",
        actor_role="manager",
        requester_employee_id="EMP-0005",
        assigned_approver_ids=trace.approver_selector.chain,
        reason="Coverage risk around the release",
    )

    decision = evaluate_veto(attempt)

    assert decision.allowed is True
    assert decision.code is VetoCode.ALLOWED
    # The original DecisionTrace is append-only; the veto is a new audit entry in T06.
    assert trace.to_payload()["outcome"] == "auto_approve"


def test_ac02_a_four_day_request_needs_a_manager_and_materialises_nothing() -> None:
    trace = evaluate(
        snapshot=snapshot(
            **{
                "request.charged_amount": Decimal("4"),
                "request.calendar_days": Decimal("4"),
            }
        )
    )

    assert trace.request_status.value == "pending_manager"
    assert trace.outcome.value == "require_manager"
    assert trace.reason_code == "ANNUAL_REQUIRES_MANAGER"
    assert trace.matched_rule_id == "leave_approval@1:annual_manager"
    assert trace.required_role == "manager"
    assert trace.approver_selector.current_approver_id == "EMP-0004"
    assert trace.veto.eligible is False


def test_ac02_an_auto_approval_ignores_alternatives() -> None:
    alternatives = AlternativesAttachment(items=({"alternative_id": "ALT-X"},))
    trace = evaluate(alternatives=alternatives)

    assert trace.outcome.value == "auto_approve"
    assert trace.alternatives.items == ()


def test_ac02_the_2026_policy_is_the_recorded_version() -> None:
    trace = evaluate()

    assert V1.version == trace.policy_version
    assert trace.policy_effective_from.isoformat() == "2026-01-01"
    assert trace.evaluated_at == EVALUATED_AT
    assert trace.evaluated_at.utcoffset() is not None
