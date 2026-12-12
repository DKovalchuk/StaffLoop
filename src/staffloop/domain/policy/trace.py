"""DecisionTrace schema and canonical payload (SPEC/15 section 9).

The trace is the immutable evidence of one policy evaluation. It carries the policy identity,
the frozen fact snapshot and its hash, every evaluated rule, the outcome, the approver
selector, alternatives and the veto window. Replay reads this payload, never current mutable
state (AC-10).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime
from types import MappingProxyType
from uuid import UUID

from staffloop.domain.policy.approval import DelegationFacts
from staffloop.domain.policy.errors import PolicyValidationError
from staffloop.domain.policy.facts import FactSnapshot
from staffloop.domain.policy.outcomes import Outcome, RequestStatus
from staffloop.domain.policy.veto import VetoWindow

EVALUATOR_VERSION = "policy-engine/1.0.0"
ALTERNATIVES_POLICY = "same_weekday_start,strict_blackout,slack_then_distance"


@dataclass(frozen=True, slots=True)
class RuleEvaluation:
    rule_id: str
    priority: int
    matched: bool
    nodes_evaluated: int
    skipped: bool = False
    error: str | None = None

    def to_payload(self) -> dict[str, object]:
        payload: dict[str, object] = {
            "rule_id": self.rule_id,
            "priority": self.priority,
            "matched": self.matched,
            "nodes_evaluated": self.nodes_evaluated,
        }
        if self.skipped:
            payload["skipped"] = True
        if self.error is not None:
            payload["error"] = self.error
        return payload


@dataclass(frozen=True, slots=True)
class TraceError:
    code: str
    message: str
    fact: str | None = None
    rule_id: str | None = None

    def to_payload(self) -> dict[str, object]:
        payload: dict[str, object] = {"code": self.code, "message": self.message}
        if self.fact is not None:
            payload["fact"] = self.fact
        if self.rule_id is not None:
            payload["rule_id"] = self.rule_id
        return payload


@dataclass(frozen=True, slots=True)
class ApproverSelector:
    required_role: str
    current_approver_id: str | None
    chain: tuple[str, ...]
    resolved_by: str
    delegation: DelegationFacts

    def to_payload(self) -> dict[str, object]:
        return {
            "required_role": self.required_role,
            "current_approver_id": self.current_approver_id,
            "chain": list(self.chain),
            "resolved_by": self.resolved_by,
            "delegation": {
                "active": self.delegation.active,
                "to_employee_id": self.delegation.to_employee_id,
                "depth": self.delegation.depth,
            },
        }


@dataclass(frozen=True, slots=True)
class AlternativesAttachment:
    """At most three ranked suggestions; never approvals (SPEC/15 section 12)."""

    items: tuple[Mapping[str, object], ...] = ()
    complete: bool = True
    policy: str = ALTERNATIVES_POLICY
    reason_code: str | None = None

    def __post_init__(self) -> None:
        if len(self.items) > 3:
            raise PolicyValidationError("policy.alternatives.too_many")
        frozen: list[Mapping[str, object]] = []
        for item in self.items:
            if not isinstance(item, Mapping):
                raise PolicyValidationError("policy.alternatives.invalid_item")
            frozen.append(MappingProxyType(dict(item)))
        object.__setattr__(self, "items", tuple(frozen))

    def to_payload(self) -> dict[str, object]:
        payload: dict[str, object] = {
            "policy": self.policy,
            "complete": self.complete,
            "items": [dict(item) for item in self.items],
        }
        if self.reason_code is not None:
            payload["reason_code"] = self.reason_code
        return payload


@dataclass(frozen=True, slots=True)
class Projections:
    is_self_approval: bool
    policy_version: int
    facts_snapshot_hash: str

    def to_payload(self) -> dict[str, object]:
        return {
            "is_self_approval": self.is_self_approval,
            "policy_version": self.policy_version,
            "facts_snapshot_hash": self.facts_snapshot_hash,
        }


@dataclass(frozen=True, slots=True)
class DecisionTrace:
    """The full, immutable DecisionTrace v1 payload."""

    trace_id: UUID
    request_id: UUID
    policy_id: str
    policy_version: int
    policy_effective_from: date
    evaluated_at: datetime
    actor_id: str
    correlation_id: str
    facts: FactSnapshot
    rules_evaluated: tuple[RuleEvaluation, ...]
    matched_rule_id: str | None
    outcome: Outcome
    request_status: RequestStatus
    reason_code: str
    required_role: str
    approver_selector: ApproverSelector
    alternatives: AlternativesAttachment
    veto: VetoWindow
    error: TraceError | None = None
    is_self_approval: bool = False
    evaluator_version: str = EVALUATOR_VERSION

    def __post_init__(self) -> None:
        if len(self.facts) > 72:
            raise PolicyValidationError("TRACE_TOO_LARGE", details={"facts": len(self.facts)})
        if len(self.facts.canonical_json().encode("utf-8")) > 256 * 1024:
            raise PolicyValidationError("TRACE_TOO_LARGE")

    def to_payload(self) -> dict[str, object]:
        return {
            "trace_id": str(self.trace_id),
            "request_id": str(self.request_id),
            "policy_id": self.policy_id,
            "policy_version": self.policy_version,
            "policy_effective_from": self.policy_effective_from.isoformat(),
            "evaluator_version": self.evaluator_version,
            "evaluated_at": self.evaluated_at.isoformat(),
            "actor_id": self.actor_id,
            "correlation_id": self.correlation_id,
            "facts_snapshot": self.facts.to_list(),
            "facts_hash": self.facts.facts_hash,
            "rules_evaluated": [rule.to_payload() for rule in self.rules_evaluated],
            "matched_rule_id": self.matched_rule_id,
            "outcome": self.outcome.value,
            "request_status": self.request_status.value,
            "reason_code": self.reason_code,
            "projections": Projections(
                is_self_approval=self.is_self_approval,
                policy_version=self.policy_version,
                facts_snapshot_hash=self.facts.facts_hash,
            ).to_payload(),
            "required_role": self.required_role,
            "approver_selector": self.approver_selector.to_payload(),
            "alternatives": self.alternatives.to_payload(),
            "error": self.error.to_payload() if self.error is not None else None,
            "veto": self.veto.to_payload(),
        }
