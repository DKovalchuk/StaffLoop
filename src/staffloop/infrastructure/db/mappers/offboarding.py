"""Explicit mappers for offboarding cases, checklist tasks and rule rows."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from staffloop.domain.offboarding.case import OffboardingCase
from staffloop.domain.offboarding.compensation import CompensationRule
from staffloop.domain.offboarding.enums import (
    NoticeEffect,
    NoticeUnit,
    OffboardingReason,
    OffboardingStatus,
    OffboardingTaskStatus,
    PositionKind,
    TaskType,
)
from staffloop.domain.offboarding.notice import NoticeRule
from staffloop.domain.offboarding.tasks import OffboardingTask


def notice_rule_to_domain(row: Any) -> NoticeRule:
    return NoticeRule(
        code=row.code,
        effect=NoticeEffect(row.effect),
        position_kind=PositionKind(row.position_kind) if row.position_kind else None,
        notice_days=int(row.notice_days),
        notice_unit=NoticeUnit(row.notice_unit),
        withdrawal_days=int(row.withdrawal_days) if row.withdrawal_days is not None else None,
        legal_basis=row.legal_basis,
        effective_from=row.effective_from,
        effective_to=row.effective_to,
        is_active=bool(row.is_active),
    )


def compensation_rule_to_domain(row: Any) -> CompensationRule:
    return CompensationRule(
        code=row.code,
        method=row.method,
        rate_basis=row.rate_basis,
        multiplier=Decimal(row.multiplier),
        legal_basis=row.legal_basis,
        absence_type_id=row.absence_type_id,
        includes_allowances=bool(row.includes_allowances),
        effective_from=row.effective_from,
        effective_to=row.effective_to,
        is_active=bool(row.is_active),
    )


def offboarding_task_to_domain(row: Any) -> OffboardingTask:
    return OffboardingTask.reconstitute(
        id=row.id,
        version=row.version,
        organization_id=row.organization_id,
        offboarding_case_id=row.offboarding_case_id,
        employee_id=row.employee_id,
        task_type=TaskType(row.task_type),
        title=row.title,
        description=row.description,
        assigned_user_id=row.assigned_user_id,
        status=OffboardingTaskStatus(row.status),
        due_at=row.due_at,
        completed_at=row.completed_at,
        completed_by_user_id=row.completed_by_user_id,
        sequence=row.sequence,
        blocked_reason=row.blocked_reason,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def offboarding_case_to_domain(row: Any, tasks: list[Any]) -> OffboardingCase:
    return OffboardingCase.reconstitute(
        id=row.id,
        version=row.version,
        organization_id=row.organization_id,
        employee_id=row.employee_id,
        case_no=row.case_no,
        status=OffboardingStatus(row.status),
        reason=OffboardingReason(row.reason),
        initiated_at=row.initiated_at,
        notice_start_date=row.notice_start_date,
        last_working_day=row.last_working_day,
        termination_date=row.termination_date,
        notice_days=row.notice_days,
        notice_basis=row.notice_basis,
        resignation_received_on=row.resignation_received_on,
        withdrawal_deadline=row.withdrawal_deadline,
        withdrawal_received_on=row.withdrawal_received_on,
        unused_leave_days=Decimal(row.unused_leave_days or 0),
        compensation_amount=(
            Decimal(row.compensation_amount) if row.compensation_amount is not None else None
        ),
        currency=row.currency or "MDL",
        settled_at=row.settled_at,
        terminated_at=row.terminated_at,
        archived_at=row.archived_at,
        cancelled_at=row.cancelled_at,
        initiated_by_user_id=row.initiated_by_user_id,
        approved_by_user_id=row.approved_by_user_id,
        created_at=row.created_at,
        updated_at=row.updated_at,
        tasks=tuple(offboarding_task_to_domain(item) for item in tasks),
    )


def offboarding_case_to_row(case: OffboardingCase) -> dict[str, Any]:
    return {
        "id": case.id,
        "organization_id": case.organization_id,
        "employee_id": case.employee_id,
        "case_no": case.case_no,
        "status": case.status.value,
        "reason": case.reason.value,
        "initiated_at": case.initiated_at,
        "notice_start_date": case.notice_start_date,
        "last_working_day": case.last_working_day,
        "termination_date": case.termination_date,
        "notice_days": case.notice_days,
        "notice_basis": case.notice_basis,
        "resignation_received_on": case.resignation_received_on,
        "withdrawal_deadline": case.withdrawal_deadline,
        "withdrawal_received_on": case.withdrawal_received_on,
        "unused_leave_days": case.unused_leave_days,
        "compensation_amount": case.compensation_amount,
        "currency": case.currency,
        "settled_at": case.settled_at,
        "terminated_at": case.terminated_at,
        "archived_at": case.archived_at,
        "cancelled_at": case.cancelled_at,
        "initiated_by_user_id": case.initiated_by_user_id,
        "approved_by_user_id": case.approved_by_user_id,
        "created_at": case.created_at,
        "updated_at": case.updated_at,
        "version": case.version,
    }


def offboarding_task_to_row(task: OffboardingTask) -> dict[str, Any]:
    return {
        "id": task.id,
        "organization_id": task.organization_id,
        "employee_id": task.employee_id,
        "offboarding_case_id": task.offboarding_case_id,
        "task_type": task.task_type.value,
        "title": task.title,
        "description": task.description,
        "assigned_user_id": task.assigned_user_id,
        "status": task.status.value,
        "due_at": task.due_at,
        "completed_at": task.completed_at,
        "completed_by_user_id": task.completed_by_user_id,
        "sequence": task.sequence,
        "blocked_reason": task.blocked_reason,
        "created_at": task.created_at,
        "updated_at": task.updated_at,
        "version": task.version,
    }
