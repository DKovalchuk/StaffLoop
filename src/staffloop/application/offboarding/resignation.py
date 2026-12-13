"""Submit a resignation and open the offboarding case (POST /me/resignation, AC-05)."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, replace
from datetime import date, datetime
from decimal import Decimal
from uuid import UUID, uuid4

from staffloop.application.absences.ports import EmployeeSnapshot
from staffloop.application.offboarding.common import (
    OFFBOARDING_ROLES,
    OffboardingUseCase,
    money,
    position_kind_for,
    request_no,
)
from staffloop.application.offboarding.ports import (
    OffboardingMutation,
    OffboardingUnitOfWork,
)
from staffloop.application.offboarding.views import (
    compensation_view,
    notice_view,
    offboarding_case_view,
    request_view,
)
from staffloop.application.ports.identity import AccessProfile, ApplicationError
from staffloop.domain.absences.request import Request
from staffloop.domain.availability.calendar import HolidayCalendar
from staffloop.domain.availability.schedule import WorkSchedule
from staffloop.domain.offboarding import (
    NoticeResult,
    NoticeRuleMissing,
    OffboardingCase,
    OffboardingReason,
    OffboardingTask,
    TaskType,
    build_offboarding_checklist,
    calculate_notice,
    unused_leave_days,
)
from staffloop.domain.offboarding.compensation import CompensationRule
from staffloop.domain.people.employee import Employee


@dataclass(frozen=True, slots=True)
class _ResignationFacts:
    """Server-computed resignation facts shared by preview and confirm (D-44)."""

    employee: Employee
    snapshot: EmployeeSnapshot
    notice: NoticeResult
    compensation_rule: CompensationRule
    compensation_days: Decimal
    tasks: tuple[OffboardingTask, ...]


class SubmitResignation(OffboardingUseCase):
    """Create the resignation inbox row, offboarding case and checklist in one transaction."""

    def execute(
        self,
        *,
        actor_user_id: UUID,
        resignation_date: date,
        ground: str,
        reason: str | None,
        requested_last_working_day: date | None,
        handover_note: str | None,
        locale: str | None,
        calendars: Mapping[int, HolidayCalendar],
        idempotency_key: str,
        request_hash: str,
        method: str,
        path: str,
        request_id: str | None = None,
    ) -> OffboardingMutation:
        now = self._now()
        with self._uow_factory() as uow:
            profile = self._profile(uow, actor_user_id)
            self._require_roles(profile, OFFBOARDING_ROLES)
            employee_id = self._self_employee(profile)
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
            case_id = uuid4()
            facts = self._facts(
                uow,
                profile=profile,
                employee_id=employee_id,
                case_id=case_id,
                resignation_date=resignation_date,
                ground=ground,
                requested_last_working_day=requested_last_working_day,
                calendars=calendars,
                now=now,
            )
            tasks = facts.tasks
            if handover_note:
                tasks = tuple(
                    replace(task, description=handover_note)
                    if task.task_type is TaskType.HANDOVER
                    else task
                    for task in tasks
                )
            employee = facts.employee
            case = OffboardingCase.initiate_resignation(
                case_id=case_id,
                organization_id=profile.organization_id,
                employee_id=employee_id,
                case_no=uow.offboarding.next_case_no(
                    organization_id=profile.organization_id, year=now.year
                ),
                submitted_on=resignation_date,
                notice=facts.notice,
                unused_leave_days=facts.compensation_days,
                currency=_currency(employee),
                initiated_by_user_id=profile.user_id,
                now=now,
                tasks=tasks,
            )
            request = Request.submit_resignation(
                request_id=uuid4(),
                organization_id=profile.organization_id,
                request_no=request_no(now),
                subject_employee_id=employee_id,
                requested_by_user_id=profile.user_id,
                created_by_user_id=profile.user_id,
                org_unit_id=facts.snapshot.org_unit_id,
                now=now,
                reason=reason,
            )
            uow.requests.add(request)
            uow.offboarding.add(case)
            previous_status = employee.status.value
            loaded_version = employee.version
            employee.begin_offboarding(now=now)
            uow.employees.save(employee, expected_version=loaded_version)
            self._audit(
                uow,
                profile=profile,
                now=now,
                action="offboarding.initiate",
                entity_type="offboarding_case",
                entity_id=case.id,
                after_state={
                    "reason": case.reason.value,
                    "notice_rule": facts.notice.rule_code,
                    "last_working_day": facts.notice.last_working_day.isoformat(),
                    "unused_leave_days": str(facts.compensation_days),
                    "request_id": str(request.id),
                },
                request_id=request_id,
            )
            self._publish(uow, case, organization_id=profile.organization_id)
            self._publish(uow, employee, organization_id=profile.organization_id)
            self._publish(uow, request, organization_id=profile.organization_id)
            pending_requests = uow.offboarding.pending_request_count(employee_id)
            body = {
                "request": request_view(request),
                "offboarding_case": offboarding_case_view(case, pending_requests=pending_requests),
                "notice": notice_view(facts.notice),
                "compensation": _compensation_body(case, facts.compensation_rule),
                "pending_requests": pending_requests,
                "trace_id": None,
                "state_transition": {
                    "from": previous_status,
                    "to": "leaving",
                    "trigger": "resignation",
                },
            }
            result = self._complete(
                uow,
                profile=profile,
                idempotency_key=idempotency_key,
                body=body,
                status_code=201,
                now=now,
            )
            uow.commit()
            return result

    def preview(
        self,
        *,
        actor_user_id: UUID,
        resignation_date: date,
        ground: str,
        requested_last_working_day: date | None,
        calendars: Mapping[int, HolidayCalendar],
    ) -> dict[str, object]:
        """Evaluate a resignation without writing (agent dry_run, D-44)."""
        now = self._now()
        with self._uow_factory() as uow:
            profile = self._profile(uow, actor_user_id)
            self._require_roles(profile, OFFBOARDING_ROLES)
            employee_id = self._self_employee(profile)
            facts = self._facts(
                uow,
                profile=profile,
                employee_id=employee_id,
                case_id=uuid4(),
                resignation_date=resignation_date,
                ground=ground,
                requested_last_working_day=requested_last_working_day,
                calendars=calendars,
                now=now,
            )
            compensation: dict[str, object] = {
                "unused_leave_days": float(facts.compensation_days),
                "amount": money(Decimal("0"), _currency(facts.employee)),
                "policy_id": facts.compensation_rule.code,
                "policy_version": 1,
            }
            return {
                "notice": notice_view(facts.notice),
                "last_working_day": facts.notice.last_working_day.isoformat(),
                "access_revocation_date": facts.notice.last_working_day.isoformat(),
                "compensation": compensation,
                "checklist_preview": [
                    {
                        "task_type": task.task_type.value,
                        "title": task.title,
                        "assigned_user_id": (
                            str(task.assigned_user_id)
                            if task.assigned_user_id is not None
                            else None
                        ),
                        "due_at": task.due_at.isoformat() if task.due_at is not None else None,
                        "sequence": task.sequence,
                    }
                    for task in facts.tasks
                ],
                "pending_requests": uow.offboarding.pending_request_count(employee_id),
                "warnings": [],
            }

    def _facts(
        self,
        uow: OffboardingUnitOfWork,
        *,
        profile: AccessProfile,
        employee_id: UUID,
        case_id: UUID,
        resignation_date: date,
        ground: str,
        requested_last_working_day: date | None,
        calendars: Mapping[int, HolidayCalendar],
        now: datetime,
    ) -> _ResignationFacts:
        """Compute the server-owned resignation facts; no write, no side effect."""
        employee = uow.employees.get(employee_id)
        if employee is None:
            raise ApplicationError("not_found", status=404)
        if uow.offboarding.active_for_employee(employee_id) is not None:
            raise ApplicationError("offboarding_exists", status=409)
        if employee.status.value not in {"active", "on_leave"}:
            raise ApplicationError("state_conflict", status=409)
        snapshot = uow.request_read.employee_snapshot(employee_id, on_date=resignation_date)
        if snapshot is None:
            raise ApplicationError("not_found", status=404)
        compensation_rule = uow.compensation_rules.get_unused_leave(
            profile.organization_id, on_date=resignation_date
        )
        if compensation_rule is None:
            raise ApplicationError("policy_not_effective", status=422)
        notice = self._notice(
            uow=uow,
            profile=profile,
            submitted_on=resignation_date,
            ground=ground,
            calendars=calendars,
            requested_last_working_day=requested_last_working_day,
            schedule=snapshot.schedule,
        )
        compensation_days = unused_leave_days(uow.offboarding.annual_leave_buckets(employee_id))
        owners = self._owners(
            uow,
            organization_id=profile.organization_id,
            manager_employee_id=employee.manager_employee_id,
            now=now,
        )
        tasks = build_offboarding_checklist(
            case_id=case_id,
            organization_id=profile.organization_id,
            employee_id=employee_id,
            now=now,
            last_working_day=notice.last_working_day,
            owners=owners,
        )
        return _ResignationFacts(
            employee=employee,
            snapshot=snapshot,
            notice=notice,
            compensation_rule=compensation_rule,
            compensation_days=compensation_days,
            tasks=tasks,
        )

    def _notice(
        self,
        *,
        uow: OffboardingUnitOfWork,
        profile: AccessProfile,
        submitted_on: date,
        ground: str,
        calendars: Mapping[int, HolidayCalendar],
        requested_last_working_day: date | None,
        schedule: WorkSchedule,
    ) -> NoticeResult:
        rules = uow.notice_rules.list_active(profile.organization_id)
        try:
            return calculate_notice(
                reason=OffboardingReason.RESIGNATION,
                ground=ground,
                submitted_on=submitted_on,
                position_kind=position_kind_for(profile),
                rules=rules,
                calendars=calendars,
                schedule=schedule,
                requested_last_working_day=requested_last_working_day,
            )
        except NoticeRuleMissing as error:
            raise ApplicationError(str(error), status=422) from error

    @staticmethod
    def _owners(
        uow: OffboardingUnitOfWork,
        *,
        organization_id: UUID,
        manager_employee_id: UUID | None,
        now: datetime,
    ) -> dict[str, UUID | None]:
        manager_user: UUID | None = None
        if manager_employee_id is not None:
            manager = uow.directory.employee(manager_employee_id)
            if manager is not None and manager.user_active:
                manager_user = manager.user_id
        if manager_user is None:
            manager_user = _first_user(uow, organization_id, "director", now)
        hr_user = _first_user(uow, organization_id, "hr", now)
        if hr_user is None:
            hr_user = _first_user(uow, organization_id, "director", now)
        if hr_user is None:
            hr_user = _first_user(uow, organization_id, "owner", now)
        accountant = _first_user(uow, organization_id, "accountant", now)
        if accountant is None:
            accountant = manager_user
        return {"manager": manager_user, "hr": hr_user, "accountant": accountant}


def _first_user(
    uow: OffboardingUnitOfWork, organization_id: UUID, role: str, now: datetime
) -> UUID | None:
    ids = uow.directory.user_ids_for_role(organization_id, role, now=now)
    return ids[0] if ids else None


def _compensation_body(case: OffboardingCase, rule: CompensationRule) -> dict[str, object]:
    body = dict(compensation_view(case))
    body["policy_id"] = rule.code
    body["policy_version"] = 1
    if rule.legal_basis:
        body["source_article"] = rule.legal_basis
    return body


def _currency(employee: Employee) -> str:
    if employee.current_contract is not None:
        return employee.current_contract.gross_salary.currency
    return "MDL"
