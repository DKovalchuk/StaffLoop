"""Initiate mutual, fixed-term, probation-failure and dismissal separations (AC-05).

The public Tier-0 route is the employee resignation. HR/director separates an employee through
this internal use case so the order is audited, unused leave is compensated and, for
probation failure/dismissal, access is revoked immediately without a statutory notice.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date, datetime
from uuid import UUID, uuid4

from staffloop.application.offboarding.common import (
    OffboardingUseCase,
    position_kind_for_roles,
    termination_reason_for,
)
from staffloop.application.offboarding.ports import (
    OffboardingMutation,
    OffboardingUnitOfWork,
)
from staffloop.application.offboarding.revocation import (
    cancel_pending_requests,
    revoke_access,
)
from staffloop.application.offboarding.views import offboarding_case_view
from staffloop.application.ports.identity import ApplicationError
from staffloop.domain.availability.calendar import HolidayCalendar
from staffloop.domain.availability.schedule import WorkSchedule
from staffloop.domain.offboarding import (
    NoticeResult,
    NoticeRuleMissing,
    OffboardingCase,
    OffboardingReason,
    TaskType,
    build_offboarding_checklist,
    calculate_notice,
    unused_leave_days,
)

_IMMEDIATE_REASONS = frozenset({OffboardingReason.PROBATION_FAIL, OffboardingReason.DISMISSAL})
_AGREEMENT_REASONS = frozenset(
    {OffboardingReason.MUTUAL_AGREEMENT, OffboardingReason.FIXED_TERM_END}
)


class InitiateSeparation(OffboardingUseCase):
    """HR/director-initiated separation with an audited order and checklist."""

    def execute(
        self,
        *,
        actor_user_id: UUID,
        employee_id: UUID,
        reason: OffboardingReason,
        effective_date: date,
        calendars: Mapping[int, HolidayCalendar],
        idempotency_key: str,
        request_hash: str,
        method: str,
        path: str,
        request_id: str | None = None,
    ) -> OffboardingMutation:
        if reason not in _IMMEDIATE_REASONS | _AGREEMENT_REASONS:
            raise ApplicationError("validation_failed", status=422)
        now = self._now()
        with self._uow_factory() as uow:
            profile = self._profile(uow, actor_user_id)
            self._require_hr_access(profile, "offboarding.initiate")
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
            if profile.employee_id == employee_id:
                raise ApplicationError("sod_self_approval", status=403)
            employee = uow.employees.get(employee_id)
            if employee is None:
                raise ApplicationError("not_found", status=404)
            if uow.offboarding.active_for_employee(employee_id) is not None:
                raise ApplicationError("offboarding_exists", status=409)
            if employee.status.value not in {"active", "on_leave"}:
                raise ApplicationError("state_conflict", status=409)
            snapshot = uow.request_read.employee_snapshot(employee_id, on_date=effective_date)
            if snapshot is None:
                raise ApplicationError("not_found", status=404)
            compensation_rule = uow.compensation_rules.get_unused_leave(
                profile.organization_id, on_date=effective_date
            )
            if compensation_rule is None:
                raise ApplicationError("policy_not_effective", status=422)
            subject_profile = self._subject_profile(uow, employee_id, now=now)
            notice = self._notice(
                uow=uow,
                organization_id=profile.organization_id,
                reason=reason,
                effective_date=effective_date,
                calendars=calendars,
                role_codes=subject_profile,
                schedule=snapshot.schedule,
                now=now,
            )
            buckets = uow.offboarding.annual_leave_buckets(employee_id)
            compensation_days = unused_leave_days(buckets)
            owners = _owners(
                uow,
                organization_id=profile.organization_id,
                manager_employee_id=employee.manager_employee_id,
                now=now,
            )
            case_id = uuid4()
            tasks = build_offboarding_checklist(
                case_id=case_id,
                organization_id=profile.organization_id,
                employee_id=employee_id,
                now=now,
                last_working_day=notice.last_working_day,
                owners=owners,
            )
            case = (
                OffboardingCase.initiate_without_notice(
                    case_id=case_id,
                    organization_id=profile.organization_id,
                    employee_id=employee_id,
                    case_no=uow.offboarding.next_case_no(
                        organization_id=profile.organization_id, year=now.year
                    ),
                    reason=reason,
                    on=notice.last_working_day,
                    unused_leave_days=compensation_days,
                    currency="MDL",
                    initiated_by_user_id=profile.user_id,
                    now=now,
                    tasks=tasks,
                )
                if reason in _IMMEDIATE_REASONS
                else OffboardingCase.initiate_by_agreement(
                    case_id=case_id,
                    organization_id=profile.organization_id,
                    employee_id=employee_id,
                    case_no=uow.offboarding.next_case_no(
                        organization_id=profile.organization_id, year=now.year
                    ),
                    reason=reason,
                    last_working_day=notice.last_working_day,
                    unused_leave_days=compensation_days,
                    currency="MDL",
                    initiated_by_user_id=profile.user_id,
                    now=now,
                    tasks=tasks,
                )
            )
            uow.offboarding.add(case)
            case_version_after_add = case.version
            previous_status = employee.status.value
            loaded_version = employee.version
            if reason in _IMMEDIATE_REASONS:
                employee.terminate_immediately(
                    now=now,
                    on=notice.last_working_day,
                    reason=termination_reason_for(reason),
                )
            else:
                employee.begin_offboarding(now=now)
            uow.employees.save(employee, expected_version=loaded_version)
            if reason in _IMMEDIATE_REASONS:
                user_id = uow.offboarding.user_for_employee(employee_id)
                if user_id is not None:
                    revoke_access(uow, user_id, now=now, revoked_by_user_id=profile.user_id)
                cancel_pending_requests(uow, employee_id, now=now)
                case.auto_complete_task(TaskType.OTHER, now=now, actor_user_id=None)
                case.auto_complete_task(TaskType.ACCESS_REVOCATION, now=now, actor_user_id=None)
                uow.offboarding.save(case, expected_version=case_version_after_add)
            delegation_id, on_behalf_of = self._delegation_evidence(profile, "offboarding.initiate")
            self._audit(
                uow,
                profile=profile,
                now=now,
                action="offboarding.order",
                entity_type="offboarding_case",
                entity_id=case.id,
                after_state={
                    "employee_id": str(employee_id),
                    "reason": reason.value,
                    "effective_date": effective_date.isoformat(),
                    "notice_days": notice.notice_days,
                    "notice_rule": notice.rule_code,
                    "unused_leave_days": str(compensation_days),
                },
                request_id=request_id,
                delegation_id=delegation_id,
                on_behalf_of_user_id=on_behalf_of,
            )
            self._publish(uow, case, organization_id=profile.organization_id)
            self._publish(uow, employee, organization_id=profile.organization_id)
            body: dict[str, object] = {
                "offboarding_case": offboarding_case_view(
                    case,
                    pending_requests=uow.offboarding.pending_request_count(employee_id),
                ),
                "employee_status": employee.status.value,
                "notice": {
                    "notice_days": notice.notice_days,
                    "notice_rule": notice.rule_code,
                    "last_working_day": notice.last_working_day.isoformat(),
                    "source_article": notice.legal_basis,
                },
                "state_transition": {
                    "from": previous_status,
                    "to": employee.status.value,
                    "trigger": reason.value,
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

    @staticmethod
    def _subject_profile(
        uow: OffboardingUnitOfWork, employee_id: UUID, *, now: datetime
    ) -> tuple[str, ...]:
        directory_employee = uow.directory.employee(employee_id)
        if directory_employee is None or directory_employee.user_id is None:
            return ("employee",)
        profile = uow.directory.load_profile(directory_employee.user_id, now=now)
        return profile.role_codes if profile is not None else ("employee",)

    def _notice(
        self,
        *,
        uow: OffboardingUnitOfWork,
        organization_id: UUID,
        reason: OffboardingReason,
        effective_date: date,
        calendars: Mapping[int, HolidayCalendar],
        role_codes: tuple[str, ...],
        schedule: WorkSchedule,
        now: datetime,
    ) -> NoticeResult:
        rules = uow.notice_rules.list_active(organization_id)
        try:
            return calculate_notice(
                reason=reason,
                ground="standard",
                submitted_on=now.date(),
                position_kind=position_kind_for_roles(role_codes),
                rules=rules,
                calendars=calendars,
                schedule=schedule,
                contract_end_date=(
                    effective_date if reason is OffboardingReason.FIXED_TERM_END else None
                ),
                agreed_last_working_day=(
                    effective_date if reason is OffboardingReason.MUTUAL_AGREEMENT else None
                ),
                order_date=(effective_date if reason in _IMMEDIATE_REASONS else None),
            )
        except NoticeRuleMissing as error:
            raise ApplicationError(str(error), status=422) from error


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
