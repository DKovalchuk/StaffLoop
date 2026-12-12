"""DecisionTrace replay and tamper detection (SPEC/15 section 9.6, AC-10)."""

from __future__ import annotations

import copy
from dataclasses import replace
from datetime import date

import pytest

from staffloop.domain.policy.facts import FactSnapshot
from staffloop.domain.policy.replay import ReplayOutcome, replay
from tests.support.policy_fixtures import (
    BASELINE,
    V1,
    V2,
    evaluate,
    snapshot,
)

pytestmark = pytest.mark.unit


def _payload() -> dict[str, object]:
    return evaluate().to_payload()


def test_a_recorded_decision_replays_to_the_same_outcome() -> None:
    result = replay(_payload(), V1)

    assert result.ok is True
    assert result.outcome is ReplayOutcome.OK


def test_a_newer_policy_version_does_not_change_a_recorded_v1_decision() -> None:
    payload = _payload()

    # V2 is effective at replay time, but replay loads the immutable v1 version.
    assert V2.version == 2
    result = replay(payload, V1)

    assert result.ok is True
    assert payload["policy_version"] == 1


def test_a_tampered_fact_snapshot_is_detected_before_re_evaluation() -> None:
    payload = copy.deepcopy(_payload())
    facts = payload["facts_snapshot"]
    assert isinstance(facts, list)
    charged = next(
        fact
        for fact in facts
        if isinstance(fact, dict) and fact["fact"] == "annual.entitlement_days"
    )
    charged["value"] = "999"

    result = replay(payload, V1)

    assert result.outcome is ReplayOutcome.TRACE_TAMPERED
    assert result.field == "facts_hash"


def test_a_policy_identity_mismatch_is_reported() -> None:
    payload = _payload()
    mismatched = replace(V1, effective_from=date(2027, 1, 1), content_hash="")

    result = replay(payload, mismatched)

    assert result.outcome is ReplayOutcome.POLICY_MISMATCH
    assert result.field == "policy_identity"


def test_a_different_policy_version_is_a_mismatch() -> None:
    result = replay(_payload(), V2)

    assert result.outcome is ReplayOutcome.POLICY_MISMATCH


def test_an_engine_version_mismatch_is_refused() -> None:
    payload = _payload()
    payload["evaluator_version"] = "policy-engine/0.9.0"

    result = replay(payload, V1)

    assert result.outcome is ReplayOutcome.REPLAY_ENGINE_MISMATCH
    assert result.field == "evaluator_version"


def test_a_changed_outcome_is_a_replay_diff_with_the_first_field() -> None:
    payload = _payload()
    payload["outcome"] = "reject"

    result = replay(payload, V1)

    assert result.outcome is ReplayOutcome.REPLAY_DIFF
    assert result.field == "outcome"
    assert result.expected == "reject"
    assert result.actual == "auto_approve"


def test_a_null_matched_rule_id_for_a_rule_outcome_is_a_replay_diff() -> None:
    payload = _payload()
    payload["matched_rule_id"] = None

    result = replay(payload, V1)

    assert result.outcome is ReplayOutcome.REPLAY_DIFF
    assert result.field == "matched_rule_id"


def test_a_fail_closed_trace_replays_to_the_same_guard_outcome() -> None:
    values = dict(BASELINE)
    values.pop("coverage.ok")
    trace = evaluate(snapshot=FactSnapshot(values))

    result = replay(trace.to_payload(), V1)

    assert trace.matched_rule_id is None
    assert trace.reason_code == "EVALUATION_ERROR"
    assert result.ok is True


def test_a_human_decision_appended_to_the_trace_does_not_change_replay() -> None:
    payload = _payload()
    payload["human_decision"] = {"status": "approved", "actor": "EMP-0004"}

    result = replay(payload, V1)

    assert result.ok is True


def test_replay_reads_only_the_frozen_snapshot() -> None:
    payload = _payload()

    # The current request/balance state changed; replay does not take it as input and the
    # recorded decision must still reproduce.
    changed_current_balance = snapshot(**{"balance.remaining_amount": 0})
    result = replay(payload, V1)

    assert changed_current_balance.value("balance.remaining_amount") == 0
    assert result.ok is True


def test_a_missing_declared_but_rule_unused_fact_replays_as_the_guard() -> None:
    values = dict(BASELINE)
    values.pop("request.starts_on")
    trace = evaluate(snapshot=FactSnapshot(values))

    assert trace.matched_rule_id is None
    assert trace.reason_code == "EVALUATION_ERROR"
    assert replay(trace.to_payload(), V1).ok is True


def test_a_self_approval_rejection_replays_to_the_same_guard_outcome() -> None:
    from tests.support.policy_fixtures import chain

    trace = evaluate(chain=chain(is_self=True))

    assert trace.matched_rule_id is None
    assert trace.outcome.value == "reject"
    assert trace.reason_code == "NO_NON_SELF_APPROVER"
    assert replay(trace.to_payload(), V1).outcome is ReplayOutcome.OK


def test_a_forged_chain_containing_the_requester_replays_as_rejected() -> None:
    from tests.support.policy_fixtures import chain

    trace = evaluate(chain=chain(employee_ids=("EMP-0005", "EMP-0004")))

    assert trace.reason_code == "NO_NON_SELF_APPROVER"
    assert replay(trace.to_payload(), V1).outcome is ReplayOutcome.OK


def test_a_snapshot_with_a_mismatched_dynamic_unit_is_tampered() -> None:
    payload = copy.deepcopy(_payload())
    facts = payload["facts_snapshot"]
    assert isinstance(facts, list)
    charged = next(
        fact
        for fact in facts
        if isinstance(fact, dict) and fact["fact"] == "request.charged_amount"
    )
    charged["unit"] = "hours"

    result = replay(payload, V1)

    assert result.outcome is ReplayOutcome.TRACE_TAMPERED
    assert result.field == "facts_snapshot"


def test_a_snapshot_with_a_unit_on_a_unitless_fact_is_tampered() -> None:
    payload = copy.deepcopy(_payload())
    facts = payload["facts_snapshot"]
    assert isinstance(facts, list)
    unitless = next(
        fact for fact in facts if isinstance(fact, dict) and fact["fact"] == "coverage.ok"
    )
    unitless["unit"] = "hours"

    result = replay(payload, V1)

    assert result.outcome is ReplayOutcome.TRACE_TAMPERED
