"""Shared policy-engine fixtures: the SPEC/15 §19.1 baseline and evaluation helpers."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

from staffloop.domain.policy.approval import (
    ApprovalChain,
    ChainLink,
    DelegationFacts,
    ResolvedBy,
)
from staffloop.domain.policy.document import PolicyDocument
from staffloop.domain.policy.engine import EvaluationRequest, evaluate_policy
from staffloop.domain.policy.facts import FactSnapshot
from staffloop.domain.policy.trace import AlternativesAttachment
from staffloop.infrastructure.policy.files import load_policy_documents

CHISINAU = ZoneInfo("Europe/Chisinau")
TRACE_ID = UUID("11111111-1111-4111-8111-111111111111")
REQUEST_ID = UUID("22222222-2222-4222-8222-222222222222")
EVALUATED_AT = datetime(2026, 3, 2, 10, 0, tzinfo=CHISINAU)

DOCUMENTS = load_policy_documents()
V1 = next(document for document in DOCUMENTS if document.version == 1)
V2 = next(document for document in DOCUMENTS if document.version == 2)

BASELINE: dict[str, object] = {
    "request.absence_type": "annual",
    "request.charged_amount": Decimal("3"),
    "request.charged_unit": "calendar_days",
    "request.calendar_days": Decimal("3"),
    "request.working_days": Decimal("3"),
    "request.hours": None,
    "request.starts_on": date(2026, 3, 16),
    "request.ends_on": date(2026, 3, 18),
    "request.submitted_at": EVALUATED_AT,
    "request.is_retroactive": False,
    "balance.bucket": "annual",
    "balance.remaining_amount": Decimal("10"),
    "balance.unit": "calendar_days",
    "balance.covers_request": True,
    "balance.shortfall_amount": Decimal("0"),
    "coverage.requirement_configured": True,
    "coverage.ok": True,
    "coverage.required_staff": 2,
    "coverage.present_staff": 3,
    "coverage.shortfall": 0,
    "coverage.affected_units": (),
    "blackout.active": False,
    "blackout.ids": (),
    "document.required": False,
    "document.present": True,
    "document.pending": False,
    "document.types": (),
    "document.missing_types": (),
    "notice.actual_days": 14,
    "notice.required_days": 3,
    "notice.unit": "calendar_days",
    "notice.satisfied": True,
    "notice.shortfall_days": 0,
    "approval.is_self": False,
    "approval.required_role": "manager",
    "approval.chain": ("EMP-0004",),
    "approval.current_approver_id": "EMP-0004",
    "approval.resolved_by": "direct",
    "requester.employee_id": "EMP-0005",
    "requester.role": "employee",
    "requester.org_unit_id": "DOCS",
    "requester.is_manager": False,
    "requester.fte": Decimal("1.0"),
    "requester.hire_date": date(2020, 1, 20),
    "requester.tenure_months": 73,
    "requester.probation_active": False,
    "delegation.active": False,
    "delegation.to_employee_id": None,
    "delegation.depth": 0,
    "annual.first_year_eligible": True,
    "annual.parts_count": 1,
    "annual.longest_part_days": Decimal("3"),
    "annual.split_plan_valid": True,
    "annual.entitlement_days": Decimal("28"),
    "sick.episode_days": Decimal("0"),
    "sick.employer_days_used": Decimal("0"),
    "sick.cap_days": 15,
    "sick.episode_employer_days": Decimal("0"),
    "sick.cnas_days": Decimal("0"),
    "schedule.kind": "weekly",
    "schedule.weekly_hours": Decimal("40"),
    "schedule.compatible": True,
    "maternity.entitlement_days": Decimal("126"),
    "maternity.within_entitlement": True,
    "parental.within_age_limit": True,
    "parental.max_age_months": 36,
    "unpaid.parental_guarantee_applies": False,
    "policy.version": 1,
    "policy.effective_from": date(2026, 1, 1),
    "calendar.holiday_count": 0,
    "calendar.holiday_dates": (),
}


def snapshot(**overrides: object) -> FactSnapshot:
    values = dict(BASELINE)
    values.update(overrides)
    return FactSnapshot(values)


def chain(
    *,
    employee_ids: tuple[str, ...] = ("EMP-0004",),
    resolved_by: ResolvedBy = ResolvedBy.DIRECT,
    is_self: bool = False,
) -> ApprovalChain:
    links = tuple(
        ChainLink(
            employee_id=identifier,
            role="director" if index == 1 else "manager",
        )
        for index, identifier in enumerate(employee_ids)
    )
    return ApprovalChain(
        links=links,
        resolved_by=resolved_by,
        delegation=DelegationFacts(),
        is_self=is_self,
    )


def _default_snapshot() -> FactSnapshot:
    return snapshot()


def _default_chain() -> ApprovalChain:
    return chain()


def evaluate(
    *,
    document: PolicyDocument = V1,
    snapshot: FactSnapshot | None = None,
    chain: ApprovalChain | None = None,
    evaluated_at: datetime = EVALUATED_AT,
    starts_on: date = date(2026, 3, 16),
    alternatives: AlternativesAttachment | None = None,
    requester_employee_id: str = "EMP-0005",
) -> Any:
    request = EvaluationRequest(
        trace_id=TRACE_ID,
        request_id=REQUEST_ID,
        actor_id="EMP-0005",
        correlation_id="req-2026-03-02-0001",
        evaluated_at=evaluated_at,
        starts_on=starts_on,
        facts=snapshot if snapshot is not None else _default_snapshot(),
        approval=chain if chain is not None else _default_chain(),
        requester_employee_id=requester_employee_id,
        alternatives=alternatives,
    )
    return evaluate_policy(document, request)
