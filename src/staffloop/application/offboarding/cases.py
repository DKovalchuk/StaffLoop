"""List, complete-task and withdraw use cases (SPEC/04 offboarding routes)."""

from __future__ import annotations

from datetime import date
from uuid import UUID

from staffloop.application.offboarding.common import TASK_ROLES, OffboardingUseCase
from staffloop.application.offboarding.ports import (
    OffboardingMutation,
    OffboardingUnitOfWork,
)
from staffloop.application.offboarding.views import (
    lifecycle_task_view,
    offboarding_case_view,
    offboarding_list_view,
)
from staffloop.application.ports.identity import AccessProfile, ApplicationError
from staffloop.domain.offboarding.enums import (
    OffboardingStatus,
    OffboardingTaskStatus,
    TaskType,
)


class ListOffboardingCases(OffboardingUseCase):
    """HR/director-with-delegation list of offboarding cases."""

    def execute(
        self,
        *,
        actor_user_id: UUID,
        status: str | None,
        employee_id: UUID | None,
        page: int,
        page_size: int,
        request_id: str | None = None,
    ) -> dict[str, object]:
        with self._uow_factory() as uow:
            profile = self._profile(uow, actor_user_id)
            self._require_hr_access(profile, "offboarding.read")
            statuses = [status] if status else None
            cases = uow.offboarding.list_for_organization(
                profile.organization_id,
                statuses=statuses,
                employee_id=employee_id,
                page=page,
                page_size=page_size,
            )
            total = uow.offboarding.count_for_organization(
                profile.organization_id,
                statuses=statuses,
                employee_id=employee_id,
            )
            pending = {
                case.employee_id: uow.offboarding.pending_request_count(case.employee_id)
                for case in cases
            }
            return offboarding_list_view(
                cases,
                page=page,
                page_size=page_size,
                total=total,
                pending_by_employee=pending,
            )


class CompleteOffboardingTask(OffboardingUseCase):
    """Complete one checklist task as its assigned owner, then advance the case."""

    def execute(
        self,
        *,
        actor_user_id: UUID,
        case_id: UUID,
        task_id: UUID,
        evidence_kind: str,
        evidence_note: str | None,
        evidence_document_id: UUID | None,
        expected_version: int,
        idempotency_key: str,
        request_hash: str,
        method: str,
        path: str,
        request_id: str | None = None,
    ) -> OffboardingMutation:
        now = self._now()
        with self._uow_factory() as uow:
            profile = self._profile(uow, actor_user_id)
            self._require_roles(profile, TASK_ROLES)
            replay = self._claim(
                uow,
                profile=profile,
                idempotency_key=idempotency_key,
                request_hash=request_hash,
                method=method,
                path=path,
                now=now,
            )
            if replay is not None:
                return replay
            self._require_evidence_document(uow, profile, evidence_document_id)
            case = uow.offboarding.get(case_id)
            if case is None or case.organization_id != profile.organization_id:
                raise ApplicationError("not_found", status=404)
            task = case.find_task(task_id)
            if task is None:
                raise ApplicationError("not_found", status=404)
            if task.assigned_user_id != profile.user_id:
                raise ApplicationError("task_not_assigned", status=403)
            if task.version != expected_version:
                raise ApplicationError("version_mismatch", status=409)
            if task.is_done:
                raise ApplicationError("task_already_done", status=409)
            before_status = case.status.value
            before_version = case.version
            case.complete_task(task_id, now=now, actor_user_id=profile.user_id)
            uow.offboarding.save(case, expected_version=before_version)
            delegation_id, on_behalf_of = self._delegation_evidence(
                profile, "offboarding.task.complete"
            )
            self._audit(
                uow,
                profile=profile,
                now=now,
                action="offboarding.task.complete",
                entity_type="lifecycle_task",
                entity_id=task.id,
                after_state={
                    "task_type": task.task_type.value,
                    "case_id": str(case.id),
                    "case_status": case.status.value,
                    "evidence_kind": evidence_kind,
                    "evidence_note": evidence_note,
                    "evidence_document_id": (
                        str(evidence_document_id) if evidence_document_id is not None else None
                    ),
                },
                request_id=request_id,
                delegation_id=delegation_id,
                on_behalf_of_user_id=on_behalf_of,
            )
            self._publish(uow, case, organization_id=profile.organization_id)
            body = {
                "task": lifecycle_task_view(task),
                "offboarding_case": offboarding_case_view(
                    case,
                    pending_requests=uow.offboarding.pending_request_count(case.employee_id),
                ),
                "remaining_tasks": case.pending_task_count,
                "state_transition": {
                    "from": before_status,
                    "to": case.status.value,
                    "trigger": "hr_offboarding_task_complete",
                },
            }
            result = self._complete(
                uow,
                profile=profile,
                idempotency_key=idempotency_key,
                body=body,
                status_code=200,
                now=now,
            )
            uow.commit()
            return result

    def preview(
        self,
        *,
        actor_user_id: UUID,
        case_id: UUID,
        task_id: UUID,
        expected_version: int,
        evidence_document_id: UUID | None = None,
    ) -> dict[str, object]:
        """Validate the assigned task and its post-completion state (agent dry_run)."""
        with self._uow_factory() as uow:
            profile = self._profile(uow, actor_user_id)
            self._require_roles(profile, TASK_ROLES)
            case = uow.offboarding.get(case_id)
            if case is None or case.organization_id != profile.organization_id:
                raise ApplicationError("not_found", status=404)
            task = case.find_task(task_id)
            if task is None:
                raise ApplicationError("not_found", status=404)
            if task.assigned_user_id != profile.user_id:
                raise ApplicationError("task_not_assigned", status=403)
            if task.version != expected_version:
                raise ApplicationError("version_mismatch", status=409)
            if task.is_done:
                raise ApplicationError("task_already_done", status=409)
            if task.status is OffboardingTaskStatus.BLOCKED:
                raise ApplicationError("state_conflict", status=409)
            self._require_evidence_document(uow, profile, evidence_document_id)
            next_status = case.status
            if next_status is OffboardingStatus.NOTICE_RUNNING:
                next_status = OffboardingStatus.HANDOVER
            if next_status is OffboardingStatus.HANDOVER and task.task_type is TaskType.PAYROLL:
                next_status = OffboardingStatus.SETTLED
            return {
                "task": {
                    "id": str(task.id),
                    "task_type": task.task_type.value,
                    "title": task.title,
                    "status": task.status.value,
                    "assigned_user_id": (
                        str(task.assigned_user_id) if task.assigned_user_id is not None else None
                    ),
                    "due_at": task.due_at.isoformat() if task.due_at is not None else None,
                    "sequence": task.sequence,
                },
                "offboarding_case_status": case.status.value,
                "remaining_tasks": case.pending_task_count - 1,
                "next_case_status": next_status.value,
                "warnings": [],
            }

    @staticmethod
    def _require_evidence_document(
        uow: OffboardingUnitOfWork,
        profile: AccessProfile,
        document_id: UUID | None,
    ) -> None:
        """Evidence may reference only a document the caller can read (SPEC/12 trust)."""
        if document_id is None:
            return
        document = uow.documents.get(document_id)
        if document is None or document.organization_id != profile.organization_id:
            raise ApplicationError("not_found", status=404)
        if {"hr", "director"} & set(profile.role_codes):
            return
        if profile.employee_id is not None and document.employee_id == profile.employee_id:
            return
        raise ApplicationError("forbidden", status=403)


class WithdrawResignation(OffboardingUseCase):
    """Withdraw a resignation inside the art. 85 window (no Tier-0 route in SPEC/05)."""

    def execute(
        self,
        *,
        actor_user_id: UUID,
        on_date: date,
        request_id: str | None = None,
    ) -> dict[str, object]:
        now = self._now()
        with self._uow_factory() as uow:
            profile = self._profile(uow, actor_user_id)
            employee_id = self._self_employee(profile)
            case = uow.offboarding.active_for_employee(employee_id)
            if case is None:
                raise ApplicationError("not_found", status=404)
            if case.reason.value != "resignation":
                raise ApplicationError("state_conflict", status=409)
            before_status = case.status.value
            before_version = case.version
            case.withdraw(now=now, on=on_date)
            employee = uow.employees.get(employee_id)
            if employee is None:
                raise ApplicationError("not_found", status=404)
            if employee.status.value == "leaving":
                loaded_version = employee.version
                employee.cancel_offboarding(now=now)
                uow.employees.save(employee, expected_version=loaded_version)
            for request in uow.requests.list_for_subject(employee_id):
                if (
                    request.request_type.value == "resignation"
                    and request.status.value == "submitted"
                ):
                    expected = request.version
                    request.cancel(now=now, reason="resignation_withdrawn")
                    uow.requests.save(request, expected_version=expected)
                    self._publish(uow, request, organization_id=profile.organization_id)
            uow.offboarding.save(case, expected_version=before_version)
            self._audit(
                uow,
                profile=profile,
                now=now,
                action="offboarding.withdraw",
                entity_type="offboarding_case",
                entity_id=case.id,
                after_state={
                    "status": case.status.value,
                    "withdrawal_received_on": on_date.isoformat(),
                },
                request_id=request_id,
            )
            self._publish(uow, case, organization_id=profile.organization_id)
            self._publish(uow, employee, organization_id=profile.organization_id)
            body: dict[str, object] = {
                "offboarding_case": offboarding_case_view(
                    case,
                    pending_requests=uow.offboarding.pending_request_count(employee_id),
                ),
                "employee_status": employee.status.value,
                "state_transition": {
                    "from": before_status,
                    "to": case.status.value,
                    "trigger": "withdraw_resignation",
                },
            }
            uow.commit()
            return body


__all__ = ["CompleteOffboardingTask", "ListOffboardingCases", "WithdrawResignation"]
