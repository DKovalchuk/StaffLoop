"""Deterministic policy evaluation pipeline (SPEC/15 sections 6–7).

``evaluate_policy`` is a pure function of an immutable policy version, a frozen fact snapshot,
the resolved non-self approval chain and the evaluation instant. It never reads the clock, the
database, the network or the LLM, and it emits one ``DecisionTrace``. Selection of the
effective version (E3) happens before this call and is owned by
``staffloop.domain.policy.catalogue``; no-version/ambiguous-version requests are rejected
without a trace because no policy identity exists to record.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from uuid import UUID

from staffloop.domain.policy.approval import ApprovalChain, DelegationFacts, select_approver
from staffloop.domain.policy.ast import evaluate_condition
from staffloop.domain.policy.document import PolicyDocument, PolicyRule
from staffloop.domain.policy.errors import ConditionEvaluationError, PolicyValidationError
from staffloop.domain.policy.facts import FactSnapshot
from staffloop.domain.policy.outcomes import OUTCOME_MAP, Outcome, RequestStatus
from staffloop.domain.policy.trace import (
    EVALUATOR_VERSION,
    AlternativesAttachment,
    ApproverSelector,
    DecisionTrace,
    RuleEvaluation,
    TraceError,
)
from staffloop.domain.policy.veto import build_veto_window

DEFAULT_VETO_WINDOW_HOURS = 24


@dataclass(frozen=True, slots=True)
class EvaluationRequest:
    """All non-policy inputs of one evaluation; assembled by the application layer."""

    trace_id: UUID
    request_id: UUID
    actor_id: str
    correlation_id: str
    evaluated_at: datetime
    starts_on: date
    facts: FactSnapshot
    approval: ApprovalChain
    requester_employee_id: str
    alternatives: AlternativesAttachment | None = None

    def __post_init__(self) -> None:
        if self.evaluated_at.tzinfo is None or self.evaluated_at.utcoffset() is None:
            raise PolicyValidationError("policy.evaluated_at.naive")
        if not isinstance(self.requester_employee_id, str) or not self.requester_employee_id:
            raise PolicyValidationError("policy.requester_id.invalid")
        if "requester.employee_id" in self.facts:
            snapshot_requester = self.facts.value("requester.employee_id")
            if snapshot_requester != self.requester_employee_id:
                raise PolicyValidationError(
                    "policy.requester.mismatch",
                    details={
                        "argument": self.requester_employee_id,
                        "snapshot": snapshot_requester,
                    },
                )


@dataclass(frozen=True, slots=True)
class _Decision:
    outcome: Outcome
    reason_code: str
    matched_rule_id: str | None
    rules_evaluated: tuple[RuleEvaluation, ...]
    error: TraceError | None
    matched_rule: PolicyRule | None = None


def evaluate_policy(document: PolicyDocument, request: EvaluationRequest) -> DecisionTrace:
    """Run guards, then the first-match rule walk, and record the trace."""
    missing = request.facts.missing(document.required_facts)
    if missing:
        decision = _fail_closed(
            request,
            rules=(),
            reason_code="EVALUATION_ERROR",
            error=TraceError(
                code="FACT_MISSING",
                message="a fact declared by the policy is absent from the snapshot",
                fact=missing[0],
            ),
        )
        return _build_trace(document, request, decision)

    sod_error = _sod_error(request)
    if sod_error is not None:
        decision = _Decision(
            outcome=Outcome.REJECT,
            reason_code="NO_NON_SELF_APPROVER",
            matched_rule_id=None,
            rules_evaluated=(),
            error=sod_error,
            matched_rule=None,
        )
        return _build_trace(document, request, decision)

    unit_error = _unit_mismatch(request)
    if unit_error is not None:
        decision = _fail_closed(
            request,
            rules=(),
            reason_code="EVALUATION_ERROR",
            error=TraceError(
                code="UNIT_MISMATCH",
                message="balance.unit and request.charged_unit disagree",
                fact=unit_error,
            ),
        )
        return _build_trace(document, request, decision)

    decision = _evaluate_rules(document, request)
    return _build_trace(document, request, decision)


def guard_rejection(
    document: PolicyDocument,
    *,
    trace_id: UUID,
    request_id: UUID,
    actor_id: str,
    correlation_id: str,
    evaluated_at: datetime,
    starts_on: date,
    facts: FactSnapshot,
    requester_employee_id: str,
    code: str,
    message: str,
) -> DecisionTrace:
    """Build the reject trace for a pre-rule guard failure with no approver chain.

    The SoD/delegation resolver raises ``ApprovalResolutionError`` before an
    ``EvaluationRequest`` can exist; the application calls this helper to record the
    ``NO_NON_SELF_APPROVER`` rejection with the same trace contract (AC-10).
    """
    if evaluated_at.tzinfo is None or evaluated_at.utcoffset() is None:
        raise PolicyValidationError("policy.evaluated_at.naive")
    selector = ApproverSelector(
        required_role="none",
        current_approver_id=None,
        chain=(),
        resolved_by="direct",
        delegation=DelegationFacts(),
    )
    return DecisionTrace(
        trace_id=trace_id,
        request_id=request_id,
        policy_id=document.policy_id,
        policy_version=document.version,
        policy_effective_from=document.effective_from,
        evaluated_at=evaluated_at,
        actor_id=actor_id,
        correlation_id=correlation_id,
        facts=facts,
        rules_evaluated=(),
        matched_rule_id=None,
        outcome=Outcome.REJECT,
        request_status=RequestStatus.REJECTED,
        reason_code=code,
        required_role="none",
        approver_selector=selector,
        alternatives=AlternativesAttachment(),
        veto=build_veto_window(eligible=False, decided_at=evaluated_at, starts_on=starts_on),
        error=TraceError(code=code, message=message),
        is_self_approval=False,
        evaluator_version=EVALUATOR_VERSION,
    )


def _evaluate_rules(document: PolicyDocument, request: EvaluationRequest) -> _Decision:
    evaluated: list[RuleEvaluation] = []
    matched: PolicyRule | None = None
    error: TraceError | None = None
    for rule in document.rules_by_priority:
        if not rule.enabled:
            evaluated.append(
                RuleEvaluation(
                    rule_id=rule.id,
                    priority=rule.priority,
                    matched=False,
                    nodes_evaluated=0,
                    skipped=True,
                )
            )
            continue
        if rule.when is None:  # pragma: no cover - PolicyRule rejects this
            raise PolicyValidationError("policy.rule.condition_required", details={"rule": rule.id})
        try:
            result = evaluate_condition(rule.when, request.facts.values)
        except ConditionEvaluationError as failure:
            evaluated.append(
                RuleEvaluation(
                    rule_id=rule.id,
                    priority=rule.priority,
                    matched=False,
                    nodes_evaluated=0,
                    error=str(failure.code),
                )
            )
            error = TraceError(
                code=failure.code.upper(),
                message="a typed condition could not be evaluated",
                fact=_detail_str(failure.details.get("fact")),
                rule_id=rule.id,
            )
            break
        evaluated.append(
            RuleEvaluation(
                rule_id=rule.id,
                priority=rule.priority,
                matched=result.value,
                nodes_evaluated=result.nodes_evaluated,
            )
        )
        if result.value:
            matched = rule
            break

    if matched is None:
        if error is None:
            error = TraceError(
                code="NO_MATCHING_RULE",
                message="no rule matched even though a total fallback exists",
            )
        return _fail_closed(
            request,
            rules=tuple(evaluated),
            reason_code="EVALUATION_ERROR",
            error=error,
        )

    matched_id = f"{document.policy_id}@{document.version}:{matched.id}"
    return _Decision(
        outcome=matched.outcome,
        reason_code=matched.reason_code,
        matched_rule_id=matched_id,
        rules_evaluated=tuple(evaluated),
        error=None,
        matched_rule=matched,
    )


def _sod_error(request: EvaluationRequest) -> TraceError | None:
    if request.approval.is_self:
        return TraceError(
            code="NO_NON_SELF_APPROVER",
            message="the resolved approver is the requester",
        )
    if request.requester_employee_id in request.approval.employee_ids:
        return TraceError(
            code="NO_NON_SELF_APPROVER",
            message="the approval chain contains the requester",
        )
    if not request.approval.links:
        return TraceError(
            code="NO_NON_SELF_APPROVER",
            message="no non-self approver exists",
        )
    return None


def _unit_mismatch(request: EvaluationRequest) -> str | None:
    facts = request.facts
    if "request.charged_unit" not in facts or "balance.unit" not in facts:
        return None
    request_unit = facts.value("request.charged_unit")
    balance_unit = facts.value("balance.unit")
    if request_unit != balance_unit:
        return "balance.unit"
    return None


def _fail_closed(
    request: EvaluationRequest,
    *,
    rules: tuple[RuleEvaluation, ...],
    reason_code: str,
    error: TraceError,
) -> _Decision:
    return _Decision(
        outcome=Outcome.REQUIRE_MANAGER,
        reason_code=reason_code,
        matched_rule_id=None,
        rules_evaluated=rules,
        error=error,
        matched_rule=None,
    )


def _build_trace(
    document: PolicyDocument, request: EvaluationRequest, decision: _Decision
) -> DecisionTrace:
    mapping = OUTCOME_MAP[decision.outcome]
    selector = ApproverSelector(
        required_role=mapping.required_role,
        current_approver_id=select_approver(request.approval, mapping.required_role),
        chain=request.approval.employee_ids,
        resolved_by=request.approval.resolved_by.value,
        delegation=request.approval.delegation,
    )
    veto = build_veto_window(
        eligible=mapping.veto_eligible and document.veto.enabled,
        window_hours=document.veto.window_hours,
        decided_at=request.evaluated_at,
        starts_on=request.starts_on,
    )
    return DecisionTrace(
        trace_id=request.trace_id,
        request_id=request.request_id,
        policy_id=document.policy_id,
        policy_version=document.version,
        policy_effective_from=document.effective_from,
        evaluated_at=request.evaluated_at,
        actor_id=request.actor_id,
        correlation_id=request.correlation_id,
        facts=request.facts,
        rules_evaluated=decision.rules_evaluated,
        matched_rule_id=decision.matched_rule_id,
        outcome=decision.outcome,
        request_status=mapping.request_status,
        reason_code=decision.reason_code,
        required_role=mapping.required_role,
        approver_selector=selector,
        alternatives=_alternatives_for(document, request, decision),
        veto=veto,
        error=decision.error,
        is_self_approval=request.approval.is_self,
        evaluator_version=EVALUATOR_VERSION,
    )


def _alternatives_for(
    document: PolicyDocument,
    request: EvaluationRequest,
    decision: _Decision,
) -> AlternativesAttachment:
    if decision.outcome in {Outcome.AUTO_APPROVE, Outcome.RECORD_ONLY}:
        return AlternativesAttachment()
    if not document.alternatives.enabled:
        return AlternativesAttachment()
    rule = decision.matched_rule
    if rule is None:
        return AlternativesAttachment()
    should_attach = (
        rule.alternatives_required
        or decision.reason_code in document.alternatives.required_for_reason_codes
    )
    if not should_attach and rule.alternatives_when is not None:
        try:
            should_attach = evaluate_condition(rule.alternatives_when, request.facts.values).value
        except ConditionEvaluationError:
            should_attach = False
    if should_attach:
        if request.alternatives is not None:
            return request.alternatives
        return AlternativesAttachment(complete=False, reason_code="NO_VALID_ALTERNATIVE")
    return AlternativesAttachment()


def _detail_str(value: object) -> str | None:
    return value if isinstance(value, str) else None
