"""Explicit mappers for requests, approvals and decision traces (T06)."""

from __future__ import annotations

import json
from decimal import Decimal
from typing import Any
from uuid import UUID

from staffloop.domain.absences.absence_type import AbsenceUnit
from staffloop.domain.absences.request import (
    Approval,
    ApprovalStatus,
    Request,
    RequestStatus,
    RequestType,
)
from staffloop.domain.policy.trace import DecisionTrace


def approval_to_domain(row: Any) -> Approval:
    return Approval.reconstitute(
        id=row.id,
        version=row.version,
        request_id=row.request_id,
        step_no=row.step_no,
        approver_user_id=row.approver_user_id,
        status=ApprovalStatus(row.status),
        is_fallback=row.is_fallback,
        delegated_from_user_id=row.delegated_from_user_id,
        decided_at=row.decided_at,
        comment=row.comment,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def request_to_domain(row: Any, approvals: list[Any]) -> Request:
    return Request.reconstitute(
        id=row.id,
        version=row.version,
        organization_id=row.organization_id,
        request_no=row.request_no,
        request_type=RequestType(row.request_type),
        absence_type_id=row.absence_type_id,
        subject_employee_id=row.subject_employee_id,
        requested_by_user_id=row.requested_by_user_id,
        created_by_user_id=row.created_by_user_id,
        org_unit_id=row.org_unit_id,
        starts_on=row.starts_on,
        ends_on=row.ends_on,
        unit=AbsenceUnit(row.unit) if row.unit is not None else None,
        days_count=Decimal(row.days_count) if row.days_count is not None else None,
        hours_count=Decimal(row.hours_count) if row.hours_count is not None else None,
        status=RequestStatus(row.status),
        policy_id=row.policy_id,
        policy_version=row.policy_version,
        current_approver_user_id=row.current_approver_user_id,
        submitted_at=row.submitted_at,
        decided_at=row.decided_at,
        materialized_at=row.materialized_at,
        closed_at=row.closed_at,
        cancelled_at=row.cancelled_at,
        vetoed_at=row.vetoed_at,
        veto_until=row.veto_until,
        reason=row.reason,
        decision_note=row.decision_note,
        approvals=tuple(approval_to_domain(item) for item in approvals),
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def request_to_row(request: Request) -> dict[str, Any]:
    return {
        "id": request.id,
        "organization_id": request.organization_id,
        "request_no": request.request_no,
        "request_type": request.request_type.value,
        "absence_type_id": request.absence_type_id,
        "subject_employee_id": request.subject_employee_id,
        "requested_by_user_id": request.requested_by_user_id,
        "created_by_user_id": request.created_by_user_id,
        "org_unit_id": request.org_unit_id,
        "starts_on": request.starts_on,
        "ends_on": request.ends_on,
        "unit": request.unit.value if request.unit is not None else None,
        "days_count": request.days_count,
        "hours_count": request.hours_count,
        "status": request.status.value,
        "policy_id": request.policy_id,
        "policy_version": request.policy_version,
        "current_approver_user_id": request.current_approver_user_id,
        "submitted_at": request.submitted_at,
        "decided_at": request.decided_at,
        "materialized_at": request.materialized_at,
        "closed_at": request.closed_at,
        "cancelled_at": request.cancelled_at,
        "vetoed_at": request.vetoed_at,
        "veto_until": request.veto_until,
        "reason": request.reason,
        "decision_note": request.decision_note,
        "updated_at": request.updated_at,
        "version": request.version,
    }


def approval_to_row(approval: Approval) -> dict[str, Any]:
    return {
        "id": approval.id,
        "request_id": approval.request_id,
        "step_no": approval.step_no,
        "approver_user_id": approval.approver_user_id,
        "delegated_from_user_id": approval.delegated_from_user_id,
        "is_fallback": approval.is_fallback,
        "status": approval.status.value,
        "decided_at": approval.decided_at,
        "comment": approval.comment,
        "updated_at": approval.updated_at,
        "version": approval.version,
    }


def trace_to_row(
    trace: DecisionTrace,
    *,
    organization_id: UUID,
    policy_row_id: UUID,
    actor_user_id: UUID | None,
    correlation_id: UUID | None,
) -> dict[str, Any]:
    """Map a DecisionTrace to the append-only ``decision_traces`` row."""
    return {
        "id": trace.trace_id,
        "organization_id": organization_id,
        "request_id": trace.request_id,
        "policy_id": policy_row_id,
        "policy_version": trace.policy_version,
        "policy_effective_from": trace.policy_effective_from,
        "evaluator_version": trace.evaluator_version,
        "evaluated_at": trace.evaluated_at,
        "actor_user_id": actor_user_id,
        "correlation_id": correlation_id,
        "facts_snapshot": trace.facts.to_list(),
        "facts_hash": trace.facts.facts_hash,
        "rules_evaluated": [rule.to_payload() for rule in trace.rules_evaluated],
        # The Tier-0 CHECK forbids NULL/empty while SPEC/15 permits a null rule id for a
        # pre-rule guard rejection. Persist a non-empty guard marker and decode it to null.
        "matched_rule_id": trace.matched_rule_id or f"GUARD:{trace.reason_code}",
        "outcome": trace.outcome.value,
        "request_status_after": trace.request_status.value,
        "reason_code": trace.reason_code,
        "required_role": trace.required_role,
        "approver_selector": json.dumps(trace.approver_selector.to_payload(), sort_keys=True),
        "alternatives": trace.alternatives.to_payload(),
        "error": trace.error.to_payload() if trace.error is not None else None,
        "veto": trace.veto.to_payload(),
        "duration_ms": None,
    }


def trace_row_to_payload(row: Any, *, policy_code: str) -> dict[str, Any]:
    """Reconstruct the trace payload used by ``replay`` and the trace endpoint."""
    return {
        "trace_id": str(row.id),
        "request_id": str(row.request_id),
        "policy_id": policy_code,
        "policy_version": row.policy_version,
        "policy_effective_from": row.policy_effective_from.isoformat(),
        "evaluator_version": row.evaluator_version,
        "evaluated_at": row.evaluated_at.isoformat(),
        "actor_id": str(row.actor_user_id) if row.actor_user_id is not None else "",
        "correlation_id": str(row.correlation_id) if row.correlation_id is not None else "",
        "facts_snapshot": row.facts_snapshot,
        "facts_hash": row.facts_hash,
        "rules_evaluated": row.rules_evaluated,
        "matched_rule_id": (
            row.matched_rule_id if row.matched_rule_id and "@" in row.matched_rule_id else None
        ),
        "outcome": row.outcome,
        "request_status": row.request_status_after,
        "reason_code": row.reason_code,
        "projections": {
            "is_self_approval": False,
            "policy_version": row.policy_version,
            "facts_snapshot_hash": row.facts_hash,
        },
        "required_role": row.required_role or "none",
        "approver_selector": (json.loads(row.approver_selector) if row.approver_selector else None),
        "alternatives": row.alternatives or {"policy": "", "complete": False, "items": []},
        "error": row.error,
        "veto": row.veto or {},
    }
