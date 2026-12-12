"""AC-10 acceptance: DecisionTrace replay and policy-version evidence.

The scenarios bind the AC-10 Gherkin to the policy-engine trace/replay boundary. Audit-chain
tampering is already covered at the persistence boundary by
``tests/integration/test_audit_log.py::test_tampering_with_a_stored_entry_breaks_the_chain``;
this module covers the trace half of the criterion.
"""

from __future__ import annotations

import copy
from decimal import Decimal

import pytest

from staffloop.domain.policy.replay import ReplayOutcome, replay
from tests.support.policy_fixtures import V1, V2, evaluate, snapshot

pytestmark = pytest.mark.acceptance


def test_ac10_replaying_a_recorded_decision_reproduces_its_outcome() -> None:
    trace = evaluate()
    payload = trace.to_payload()

    result = replay(payload, V1)

    assert result.ok is True
    assert payload["outcome"] == "auto_approve"
    assert payload["request_status"] == "auto_approved"
    assert payload["matched_rule_id"] == "leave_approval@1:annual_auto"
    assert payload["facts_hash"] is not None


def test_ac10_a_recorded_decision_keeps_its_policy_version_after_a_policy_change() -> None:
    payload = evaluate().to_payload()

    # V2 is effective for new requests, but the recorded decision keeps v1.
    assert V2.effective_from.isoformat() == "2028-01-01"
    result = replay(payload, V1)

    assert result.ok is True
    assert payload["policy_version"] == 1
    assert payload["policy_effective_from"] == "2026-01-01"


def test_ac10_replay_uses_the_recorded_snapshot_after_newer_decisions() -> None:
    recorded = evaluate().to_payload()
    newer = evaluate(snapshot=snapshot(**{"request.charged_amount": Decimal("2")})).to_payload()

    result = replay(recorded, V1)

    assert recorded["facts_hash"] != newer["facts_hash"]
    assert result.ok is True


def test_ac10_a_modified_payload_is_detected_as_tampering() -> None:
    payload = copy.deepcopy(evaluate().to_payload())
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
