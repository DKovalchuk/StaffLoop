"""Typed policy engine (SPEC/15).

Pure domain package: fact vocabulary, typed condition AST, policy document compiler,
effective-dated catalogue, evaluation and trace. It performs no I/O and reads no clock; the
application supplies facts, the evaluation instant and the immutable policy version.
"""

from staffloop.domain.policy.approval import (
    ApprovalChain,
    ApprovalResolutionError,
    ChainLink,
    Delegation,
    Person,
    Requester,
    ResolvedBy,
    resolve_approval_chain,
    select_approver,
)
from staffloop.domain.policy.ast import (
    AllNode,
    AnyNode,
    ConditionNode,
    ConditionResult,
    LeafNode,
    NotNode,
    Operator,
    collect_facts,
    evaluate_condition,
    is_total,
    parse_condition,
    to_mapping,
)
from staffloop.domain.policy.catalogue import (
    find_version,
    local_selection_date,
    select_policy,
    validate_catalogue,
)
from staffloop.domain.policy.document import (
    AlternativesPolicy,
    PolicyDocument,
    PolicyRule,
    PolicyScope,
    PolicyStatus,
    VetoPolicy,
    parse_policy_config,
)
from staffloop.domain.policy.engine import (
    EvaluationRequest,
    evaluate_policy,
    guard_rejection,
)
from staffloop.domain.policy.errors import (
    ConditionEvaluationError,
    PolicyValidationError,
    PolicyVersionError,
)
from staffloop.domain.policy.facts import (
    FACT_VOCABULARY,
    FactSnapshot,
    FactType,
    canonical_decimal,
)
from staffloop.domain.policy.outcomes import OUTCOME_MAP, Outcome, RequestStatus
from staffloop.domain.policy.replay import ReplayOutcome, ReplayResult, replay
from staffloop.domain.policy.sick_split import (
    SickPayer,
    SickSegment,
    SickSplit,
    calculate_sick_split,
)
from staffloop.domain.policy.trace import (
    AlternativesAttachment,
    ApproverSelector,
    DecisionTrace,
    RuleEvaluation,
    TraceError,
)
from staffloop.domain.policy.veto import (
    VetoAttempt,
    VetoCode,
    VetoDecision,
    VetoState,
    VetoWindow,
    build_veto_window,
    evaluate_veto,
)

__all__ = [
    "AlternativesAttachment",
    "AlternativesPolicy",
    "AllNode",
    "AnyNode",
    "ApprovalChain",
    "ApprovalResolutionError",
    "ApproverSelector",
    "AnyNode",
    "ChainLink",
    "ConditionNode",
    "ConditionResult",
    "ConditionEvaluationError",
    "DecisionTrace",
    "Delegation",
    "EvaluationRequest",
    "FACT_VOCABULARY",
    "FactSnapshot",
    "FactType",
    "LeafNode",
    "NotNode",
    "OUTCOME_MAP",
    "Operator",
    "Outcome",
    "Person",
    "PolicyDocument",
    "PolicyRule",
    "PolicyScope",
    "PolicyStatus",
    "PolicyValidationError",
    "PolicyVersionError",
    "ReplayOutcome",
    "ReplayResult",
    "Requester",
    "ResolvedBy",
    "RuleEvaluation",
    "SickPayer",
    "SickSegment",
    "SickSplit",
    "TraceError",
    "RequestStatus",
    "VetoAttempt",
    "VetoPolicy",
    "VetoCode",
    "VetoDecision",
    "VetoState",
    "VetoWindow",
    "build_veto_window",
    "calculate_sick_split",
    "canonical_decimal",
    "collect_facts",
    "evaluate_condition",
    "evaluate_policy",
    "evaluate_veto",
    "guard_rejection",
    "find_version",
    "is_total",
    "local_selection_date",
    "parse_condition",
    "parse_policy_config",
    "replay",
    "resolve_approval_chain",
    "select_approver",
    "select_policy",
    "to_mapping",
    "validate_catalogue",
]
