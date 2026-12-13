"""Read models for the offboarding UI (T09 P09 and the employee resignation result)."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime
from uuid import UUID, uuid4

from staffloop.application.offboarding.common import OFFBOARDING_ROLES, OffboardingUseCase
from staffloop.application.offboarding.ports import (
    OffboardingUnitOfWork,
)
from staffloop.application.offboarding.views import lifecycle_task_view, offboarding_case_view
from staffloop.application.ports.identity import ApplicationError
from staffloop.domain.identity_access.access import AuthorizationDenied
from staffloop.domain.offboarding.case import OffboardingCase
from staffloop.domain.offboarding.enums import OffboardingStatus

_ACTIVE_STATUSES = (
    OffboardingStatus.INITIATED.value,
    OffboardingStatus.NOTICE_RUNNING.value,
    OffboardingStatus.HANDOVER.value,
    OffboardingStatus.SETTLED.value,
    OffboardingStatus.TERMINATED.value,
)
_ALL_STATUSES = {item.value for item in OffboardingStatus}
_TASK_KEY_PREFIX = "offboarding.task."
_TIMELINE = (
    OffboardingStatus.INITIATED,
    OffboardingStatus.NOTICE_RUNNING,
    OffboardingStatus.HANDOVER,
    OffboardingStatus.SETTLED,
    OffboardingStatus.TERMINATED,
    OffboardingStatus.ARCHIVED,
)


class ReadOffboardingBoard(OffboardingUseCase):
    """Full HR/director board or a task-owner view of the cases they own work in."""

    def execute(
        self,
        *,
        actor_user_id: UUID,
        status: str | None = None,
        employee_id: UUID | None = None,
        page_size: int = 100,
    ) -> dict[str, object]:
        if status is not None and status not in _ALL_STATUSES:
            raise ApplicationError("validation_failed", status=422)
        now = self._now()
        with self._uow_factory() as uow:
            profile = self._profile(uow, actor_user_id)
            can_view_all = _can_view_all(profile)
            cases = uow.offboarding.list_for_organization(
                profile.organization_id,
                statuses=[status] if status else None,
                employee_id=employee_id,
                page=1,
                page_size=page_size,
            )
            if not can_view_all:
                cases = tuple(
                    case
                    for case in cases
                    if any(
                        task.assigned_user_id == profile.user_id and not task.is_done
                        for task in case.tasks
                    )
                )
                if not cases:
                    raise AuthorizationDenied("forbidden", status=403)
            employee_names = uow.offboarding_read.employee_names(
                [case.employee_id for case in cases]
            )
            user_ids = [
                user_id
                for case in cases
                for task in case.tasks
                for user_id in (task.assigned_user_id, task.completed_by_user_id)
                if user_id is not None
            ]
            user_names = uow.offboarding_read.user_names(user_ids)
            rows = [
                _case_row(
                    uow,
                    case,
                    now=now,
                    viewer_user_id=profile.user_id,
                    employee_names=employee_names,
                    user_names=user_names,
                )
                for case in cases
            ]
            return {
                "items": rows,
                "can_view_all": can_view_all,
                "status": status,
                "employee_id": str(employee_id) if employee_id is not None else None,
            }


class ReadMyOffboardingCase(OffboardingUseCase):
    """Self-only projection for the resignation result on P03."""

    def execute(self, *, actor_user_id: UUID, case_id: UUID) -> dict[str, object]:
        now = self._now()
        with self._uow_factory() as uow:
            profile = self._profile(uow, actor_user_id)
            if profile.employee_id is None:
                raise AuthorizationDenied("forbidden", status=403)
            case = uow.offboarding.get(case_id)
            if case is None or case.employee_id != profile.employee_id:
                raise ApplicationError("not_found", status=404)
            employee_names = uow.offboarding_read.employee_names([case.employee_id])
            user_ids = [
                task.assigned_user_id for task in case.tasks if task.assigned_user_id is not None
            ]
            user_names = uow.offboarding_read.user_names(user_ids)
            return _case_row(
                uow,
                case,
                now=now,
                viewer_user_id=profile.user_id,
                employee_names=employee_names,
                user_names=user_names,
            )


class ResignationEligibility(OffboardingUseCase):
    """Whether the signed-in employee may submit a resignation now."""

    def execute(self, *, actor_user_id: UUID) -> dict[str, object]:
        with self._uow_factory() as uow:
            profile = self._profile(uow, actor_user_id)
            if not set(profile.role_codes) & OFFBOARDING_ROLES:
                return {
                    "can_resign": False,
                    "reason_code": "forbidden",
                    "active_case_id": None,
                    "active_case_status": None,
                }
            if profile.employee_id is None:
                return {
                    "can_resign": False,
                    "reason_code": "no_employee",
                    "active_case_id": None,
                    "active_case_status": None,
                }
            employee = uow.employees.get(profile.employee_id)
            if employee is None:
                return {
                    "can_resign": False,
                    "reason_code": "no_employee",
                    "active_case_id": None,
                    "active_case_status": None,
                }
            case = uow.offboarding.active_for_employee(profile.employee_id)
            if case is not None:
                return {
                    "can_resign": False,
                    "reason_code": "offboarding_exists",
                    "active_case_id": str(case.id),
                    "active_case_status": case.status.value,
                }
            if employee.status.value not in {"active", "on_leave"}:
                return {
                    "can_resign": False,
                    "reason_code": "state_conflict",
                    "active_case_id": None,
                    "active_case_status": None,
                }
            return {
                "can_resign": True,
                "reason_code": None,
                "active_case_id": None,
                "active_case_status": None,
            }


def _can_view_all(profile: object) -> bool:
    from staffloop.application.ports.identity import AccessProfile

    assert isinstance(profile, AccessProfile)
    if "offboarding.read" not in profile.permissions:
        return False
    if "hr" in profile.role_codes:
        return True
    return any(
        grant.scope in {"all", "offboarding"} and "offboarding.read" in grant.permissions
        for grant in profile.delegated_grants
    )


def _case_row(
    uow: OffboardingUnitOfWork,
    case: OffboardingCase,
    *,
    now: datetime,
    viewer_user_id: UUID,
    employee_names: Mapping[UUID, str],
    user_names: Mapping[UUID, str],
) -> dict[str, object]:
    pending = uow.offboarding.pending_request_count(case.employee_id)
    row = offboarding_case_view(case, pending_requests=pending)
    tasks: list[dict[str, object]] = []
    for task in case.tasks:
        item = lifecycle_task_view(task)
        item["assignee_name"] = (
            user_names.get(task.assigned_user_id, "") if task.assigned_user_id else ""
        )
        item["overdue"] = bool(task.due_at is not None and not task.is_done and task.due_at < now)
        item["is_mine"] = task.assigned_user_id == viewer_user_id
        item["can_complete"] = bool(item["is_mine"] and not task.is_done)
        item["title_key"] = _title_key(task.task_type.value, task.title)
        item["idempotency_key"] = uuid4().hex
        tasks.append(item)
    row["checklist"] = tasks
    row["employee_name"] = employee_names.get(case.employee_id, "")
    row["timeline"] = _timeline(case.status)
    row["progress_done"] = sum(1 for task in case.tasks if task.is_done)
    row["progress_total"] = len(case.tasks)
    row["my_tasks"] = [
        task for task in tasks if task["is_mine"] and task["can_complete"] is not False
    ]
    row["notice_start_date"] = (
        case.notice_start_date.isoformat() if case.notice_start_date else None
    )
    row["withdrawal_deadline"] = (
        case.withdrawal_deadline.isoformat() if case.withdrawal_deadline else None
    )
    row["resignation_received_on"] = (
        case.resignation_received_on.isoformat() if case.resignation_received_on else None
    )
    return row


_TASK_TITLE_KEYS = {
    "handover": "offboarding.task.handover",
    "access_revocation": "offboarding.task.access_revocation",
    "exit_interview": "offboarding.task.exit_interview",
    "payroll": "offboarding.task.final_settlement",
    "asset_return": "offboarding.task.asset_return",
    "other": "offboarding.task.cancel_pending_requests",
}


def _title_key(task_type: str, title: str) -> str | None:
    if title.startswith(_TASK_KEY_PREFIX):
        return title
    return _TASK_TITLE_KEYS.get(task_type) if task_type != "other" else None


def _timeline(status: OffboardingStatus) -> list[dict[str, str]]:
    order = list(_TIMELINE)
    if status is OffboardingStatus.CANCELLED:
        order = [OffboardingStatus.INITIATED, OffboardingStatus.CANCELLED]
    index = order.index(status) if status in order else -1
    return [
        {
            "status": item.value,
            "state": "done" if position < index else "current" if position == index else "future",
        }
        for position, item in enumerate(order)
    ]
