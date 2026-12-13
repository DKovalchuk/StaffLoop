"""Serializable views for the offboarding API (SPEC/04 schemas)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

from staffloop.application.offboarding.common import money
from staffloop.domain.absences.request import Request
from staffloop.domain.offboarding.case import OffboardingCase
from staffloop.domain.offboarding.enums import OffboardingReason
from staffloop.domain.offboarding.notice import NoticeResult
from staffloop.domain.offboarding.tasks import OffboardingTask

_TRIGGER = {
    OffboardingReason.RESIGNATION: "resignation",
    OffboardingReason.MUTUAL_AGREEMENT: "mutual",
    OffboardingReason.FIXED_TERM_END: "fixed_term_end",
    OffboardingReason.PROBATION_FAIL: "probation_fail",
    OffboardingReason.DISMISSAL: "dismissal",
}


def notice_view(result: NoticeResult) -> dict[str, object]:
    return {
        "notice_days": result.notice_days,
        "notice_rule": result.rule_code,
        "last_working_day": result.last_working_day.isoformat(),
        "source_article": result.legal_basis,
    }


def case_notice_view(case: OffboardingCase) -> dict[str, object]:
    return {
        "notice_days": case.notice_days or 0,
        "notice_rule": case.notice_basis or "no_statutory_notice",
        "last_working_day": _last_day(case).isoformat(),
        "source_article": case.notice_basis or "no statutory notice asserted",
    }


def compensation_view(
    case: OffboardingCase,
    *,
    policy_id: str = "compensation",
    policy_version: int = 1,
    source_article: str = "Codul muncii art. 119(1)",
) -> dict[str, object]:
    amount = case.compensation_amount if case.compensation_amount is not None else Decimal("0")
    return {
        "unused_leave_days": float(case.unused_leave_days),
        "amount": money(amount, case.currency),
        "policy_id": policy_id,
        "policy_version": policy_version,
        "source_article": source_article,
    }


def lifecycle_task_view(task: OffboardingTask) -> dict[str, object]:
    return {
        "id": str(task.id),
        "task_type": task.task_type.value,
        "title": task.title,
        "description": task.description,
        "assigned_user_id": str(task.assigned_user_id) if task.assigned_user_id else None,
        "status": task.status.value,
        "due_at": task.due_at.isoformat() if task.due_at is not None else None,
        "blocked_reason": task.blocked_reason,
        "completed_at": task.completed_at.isoformat() if task.completed_at is not None else None,
        "completed_by_user_id": (
            str(task.completed_by_user_id) if task.completed_by_user_id else None
        ),
        "sequence": task.sequence,
        "version": task.version,
    }


def offboarding_case_view(case: OffboardingCase, *, pending_requests: int) -> dict[str, object]:
    last_day = _last_day(case)
    return {
        "id": str(case.id),
        "employee_id": str(case.employee_id),
        "trigger": _TRIGGER[case.reason],
        "status": case.status.value,
        "notice": case_notice_view(case),
        "last_working_day": last_day.isoformat(),
        "access_revocation_date": last_day.isoformat(),
        "compensation": compensation_view(case),
        "checklist": [lifecycle_task_view(task) for task in case.tasks],
        "pending_requests": pending_requests,
        "version": case.version,
        "created_at": case.created_at.isoformat(),
        "updated_at": case.updated_at.isoformat(),
    }


def offboarding_list_view(
    cases: tuple[OffboardingCase, ...],
    *,
    page: int,
    page_size: int,
    total: int,
    pending_by_employee: dict[Any, int] | None = None,
) -> dict[str, object]:
    counts = pending_by_employee or {}
    pages = max(1, (total + page_size - 1) // page_size)
    return {
        "items": [
            offboarding_case_view(case, pending_requests=counts.get(case.employee_id, 0))
            for case in cases
        ],
        "meta": {
            "page": page,
            "page_size": page_size,
            "total": total,
            "pages": pages,
        },
    }


def request_view(request: Request) -> dict[str, object]:
    """Resignation inbox row; absence-specific fields stay null."""
    return {
        "id": str(request.id),
        "request_no": request.request_no,
        "request_type": request.request_type.value,
        "requested_by_user_id": str(request.requested_by_user_id),
        "subject_employee_id": str(request.subject_employee_id),
        "org_unit_id": str(request.org_unit_id),
        "status": request.status.value,
        "absence_type": None,
        "date_range": None,
        "unit": None,
        "days_count": None,
        "hours_count": None,
        "current_approver_user_id": (
            str(request.current_approver_user_id) if request.current_approver_user_id else None
        ),
        "policy_id": None,
        "policy_version": None,
        "decision_trace_id": None,
        "absence_id": None,
        "version": request.version,
        "created_at": request.created_at.isoformat(),
        "updated_at": request.updated_at.isoformat(),
    }


def _last_day(case: OffboardingCase) -> date:
    resolved = case.termination_date or case.last_working_day
    if resolved is None:
        raise ValueError("offboarding case has no last working day")
    return resolved
