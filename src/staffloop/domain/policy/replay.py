"""DecisionTrace replay (SPEC/15 section 9.6, AC-10).

Replay loads the immutable policy version named by the trace, verifies the fact snapshot hash,
re-evaluates the stored facts and compares the recorded outcome. It never reads the currently
active policy, the clock, a request or a balance (AC-10 scenario 1).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum

from staffloop.domain.policy.ast import evaluate_condition
from staffloop.domain.policy.document import PolicyDocument, PolicyRule
from staffloop.domain.policy.errors import (
    ConditionEvaluationError,
    PolicyValidationError,
)
from staffloop.domain.policy.facts import FactSnapshot
from staffloop.domain.policy.outcomes import OUTCOME_MAP
from staffloop.domain.policy.trace import EVALUATOR_VERSION


class ReplayOutcome(StrEnum):
    OK = "REPLAY_OK"
    TRACE_TAMPERED = "TRACE_TAMPERED"
    POLICY_MISMATCH = "POLICY_MISMATCH"
    REPLAY_ENGINE_MISMATCH = "REPLAY_ENGINE_MISMATCH"
    REPLAY_DIFF = "REPLAY_DIFF"


@dataclass(frozen=True, slots=True)
class ReplayResult:
    outcome: ReplayOutcome
    field: str | None = None
    expected: object | None = None
    actual: object | None = None

    @property
    def ok(self) -> bool:
        return self.outcome is ReplayOutcome.OK


def replay(
    trace: Mapping[str, object],
    document: PolicyDocument,
    *,
    current_engine_version: str = EVALUATOR_VERSION,
) -> ReplayResult:
    """Replay one stored trace against its immutable policy version."""
    if not isinstance(trace, Mapping):
        raise PolicyValidationError("policy.replay.invalid_trace")
    policy_id = trace.get("policy_id")
    policy_version = trace.get("policy_version")
    effective_from = trace.get("policy_effective_from")
    if (
        policy_id != document.policy_id
        or policy_version != document.version
        or effective_from != document.effective_from.isoformat()
    ):
        return ReplayResult(
            outcome=ReplayOutcome.POLICY_MISMATCH,
            field="policy_identity",
            expected={
                "policy_id": document.policy_id,
                "version": document.version,
                "effective_from": document.effective_from.isoformat(),
            },
            actual={
                "policy_id": policy_id,
                "version": policy_version,
                "effective_from": effective_from,
            },
        )
    if trace.get("evaluator_version") != current_engine_version:
        return ReplayResult(
            outcome=ReplayOutcome.REPLAY_ENGINE_MISMATCH,
            field="evaluator_version",
            expected=current_engine_version,
            actual=trace.get("evaluator_version"),
        )

    facts_payload = trace.get("facts_snapshot")
    facts_hash = trace.get("facts_hash")
    if not isinstance(facts_payload, list) or not isinstance(facts_hash, str):
        raise PolicyValidationError("policy.replay.invalid_trace")
    try:
        snapshot = FactSnapshot.from_payload(facts_payload)
    except PolicyValidationError:
        return ReplayResult(
            outcome=ReplayOutcome.TRACE_TAMPERED,
            field="facts_snapshot",
        )
    if snapshot.facts_hash != facts_hash:
        return ReplayResult(
            outcome=ReplayOutcome.TRACE_TAMPERED,
            field="facts_hash",
            expected=facts_hash,
            actual=snapshot.facts_hash,
        )

    replayed = _replay(document, snapshot, trace)
    for field, actual_value in (
        ("matched_rule_id", replayed.matched_rule_id),
        ("outcome", replayed.outcome),
        ("request_status", replayed.request_status),
        ("reason_code", replayed.reason_code),
    ):
        expected_value = trace.get(field)
        if expected_value != actual_value:
            return ReplayResult(
                outcome=ReplayOutcome.REPLAY_DIFF,
                field=field,
                expected=expected_value,
                actual=actual_value,
            )
    return ReplayResult(outcome=ReplayOutcome.OK)


@dataclass(frozen=True, slots=True)
class _Replayed:
    matched_rule_id: str | None
    outcome: str
    request_status: str
    reason_code: str


def _replay(
    document: PolicyDocument,
    snapshot: FactSnapshot,
    trace: Mapping[str, object],
) -> _Replayed:
    """Reproduce the pre-rule guards, then the first-match walk."""
    if snapshot.missing(document.required_facts):
        return _guard("EVALUATION_ERROR")
    if _sod_failed(snapshot, trace):
        return _guard("NO_NON_SELF_APPROVER")
    if _unit_mismatch(snapshot):
        return _guard("EVALUATION_ERROR")
    return _evaluate_rules(document, snapshot)


def _guard(reason_code: str) -> _Replayed:
    if reason_code == "NO_NON_SELF_APPROVER":
        return _Replayed(
            matched_rule_id=None,
            outcome="reject",
            request_status="rejected",
            reason_code=reason_code,
        )
    return _Replayed(
        matched_rule_id=None,
        outcome="require_manager",
        request_status="pending_manager",
        reason_code=reason_code,
    )


def _sod_failed(snapshot: FactSnapshot, trace: Mapping[str, object]) -> bool:
    projections = trace.get("projections")
    if isinstance(projections, Mapping) and projections.get("is_self_approval") is True:
        return True
    selector = trace.get("approver_selector")
    if not isinstance(selector, Mapping):
        return True
    chain = selector.get("chain")
    if not isinstance(chain, (list, tuple)) or not chain:
        return True
    requester = (
        snapshot.value("requester.employee_id") if "requester.employee_id" in snapshot else None
    )
    return isinstance(requester, str) and requester in chain


def _unit_mismatch(snapshot: FactSnapshot) -> bool:
    if "request.charged_unit" not in snapshot or "balance.unit" not in snapshot:
        return False
    return snapshot.value("request.charged_unit") != snapshot.value("balance.unit")


def _evaluate_rules(document: PolicyDocument, snapshot: FactSnapshot) -> _Replayed:
    for rule in document.rules_by_priority:
        if not rule.enabled or rule.when is None:
            continue
        try:
            result = evaluate_condition(rule.when, snapshot.values)
        except ConditionEvaluationError:
            return _Replayed(
                matched_rule_id=None,
                outcome="require_manager",
                request_status="pending_manager",
                reason_code="EVALUATION_ERROR",
            )
        if result.value:
            return _matched(rule, document)
    return _Replayed(
        matched_rule_id=None,
        outcome="require_manager",
        request_status="pending_manager",
        reason_code="EVALUATION_ERROR",
    )


def _matched(rule: PolicyRule, document: PolicyDocument) -> _Replayed:
    mapping = OUTCOME_MAP[rule.outcome]
    return _Replayed(
        matched_rule_id=f"{document.policy_id}@{document.version}:{rule.id}",
        outcome=rule.outcome.value,
        request_status=mapping.request_status.value,
        reason_code=rule.reason_code,
    )
