"""Fact assembly for one leave/sick evaluation (SPEC/15 §7.5).

The assembler is pure application logic: it reads through ``RequestReadModel``, computes the
typed snapshot in the fixed order of SPEC/15, selects the effective policy and resolves the
non-self approver chain. It never writes, never reads the wall clock and never calls the LLM.

Missing inputs fail closed: an unavailable calendar or employee is a typed application error,
not a defaulted fact.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal
from uuid import UUID
from zoneinfo import ZoneInfo

from staffloop.application.absences.ports import (
    AnnualPart,
    ApprovalData,
    CoverageContext,
    EmployeeSnapshot,
    RequestReadModel,
    RequestReadModelData,
)
from staffloop.application.ports.identity import ApplicationError
from staffloop.domain.absences.absence_type import AbsenceCode, AbsenceType, AbsenceUnit
from staffloop.domain.absences.accrual import (
    AnnualAccrual,
    calculate_annual_accrual,
    completed_months,
)
from staffloop.domain.absences.balance import LeaveBalance
from staffloop.domain.availability.alternatives import (
    AlternativeContext,
    AlternativeOptions,
    AlternativeRequest,
    NoticeUnit,
    generate_alternatives,
)
from staffloop.domain.availability.blackout import BlackoutResult, match_blackouts
from staffloop.domain.availability.calendar import HolidayCalendar
from staffloop.domain.availability.duration import ChargedDuration, calculate_duration
from staffloop.domain.availability.schedule import WorkSchedule
from staffloop.domain.policy.approval import (
    ApprovalChain,
    ApprovalResolutionError,
    ResolvedBy,
    resolve_approval_chain,
    select_approver,
)
from staffloop.domain.policy.catalogue import select_policy as select_effective_policy
from staffloop.domain.policy.document import PolicyDocument
from staffloop.domain.policy.facts import FactSnapshot
from staffloop.domain.policy.sick_split import SickSplit, calculate_sick_split
from staffloop.domain.policy.trace import AlternativesAttachment
from staffloop.domain.shared.value_objects import DateRange

CHISINAU = ZoneInfo("Europe/Chisinau")
DEFAULT_ANNUAL_SPLIT_MIN_DAYS = Decimal("14")
DEFAULT_FIRST_YEAR_MONTHS = 6
DEFAULT_MATERNITY_DAYS = Decimal("126")
NOTICE_POLICY: dict[AbsenceCode, tuple[int, NoticeUnit]] = {
    AbsenceCode.ANNUAL: (3, NoticeUnit.CALENDAR_DAYS),
    AbsenceCode.UNPAID: (7, NoticeUnit.CALENDAR_DAYS),
    AbsenceCode.TIME_OFF: (1, NoticeUnit.WORKING_DAYS),
}
BALANCE_BUCKETS: dict[AbsenceCode, str] = {
    AbsenceCode.ANNUAL: "annual",
    AbsenceCode.TIME_OFF: "time_off_quota",
}


@dataclass(frozen=True, slots=True)
class LeaveRequestInput:
    """The command fields the assembler needs; the use case computes the rest."""

    request_id: UUID
    employee_id: UUID
    requester_user_id: UUID
    absence_type_id: UUID
    absence_type: AbsenceType
    starts_on: date
    ends_on: date
    unit: AbsenceUnit
    submitted_at: datetime
    requested_amount: Decimal | None = None
    certificate_present: bool = False
    document_ids: tuple[UUID, ...] = ()


@dataclass(frozen=True, slots=True)
class AssembledFacts:
    """Everything one policy evaluation consumes, plus the selected policy identity."""

    snapshot: FactSnapshot
    policy: PolicyDocument
    duration: ChargedDuration
    data: RequestReadModelData
    approval_chain: ApprovalChain | None
    approval_error: ApprovalResolutionError | None
    sick_split: SickSplit | None
    notice_required_days: int | None
    notice_actual_days: int
    notice_unit: NoticeUnit
    document_present: bool
    alternatives: AlternativesAttachment


class LeaveFactsAssembler:
    """Build the typed snapshot for a leave or sick request."""

    def __init__(self, read_model: RequestReadModel) -> None:
        self._read = read_model

    def assemble(
        self,
        command: LeaveRequestInput,
        *,
        policy_documents: tuple[PolicyDocument, ...],
    ) -> AssembledFacts:
        employee = self._read.employee_snapshot(
            command.employee_id,
            on_date=command.starts_on,
        )
        if employee is None:
            raise ApplicationError("employee_not_found", status=404)
        if employee.status in {"terminated", "alumni"}:
            raise ApplicationError("employee_not_active", status=422)
        if employee.status == "leaving":
            raise ApplicationError("employee_leaving", status=422)

        policy = select_effective_policy(
            policy_documents,
            submitted_at=command.submitted_at,
            absence_type=command.absence_type.code.value,
            org_unit_path=tuple(str(unit_id) for unit_id in employee.org_unit_path),
        )
        calendar = self._calendar(employee.organization_id, command.starts_on.year)
        duration = self._duration(command, employee.schedule, calendar)
        charged = (
            command.requested_amount
            if command.requested_amount is not None
            else duration.charged_amount
        )
        if charged <= 0:
            raise ApplicationError("request_charge_invalid", status=422)
        local_submitted = command.submitted_at.astimezone(CHISINAU).date()
        is_retroactive = local_submitted > command.starts_on

        balance = self._balance(employee, command, charged)
        annual_accrual = self._annual_accrual(employee, command, balance)
        coverage = self._read.coverage(
            employee=employee,
            calendar=calendar,
            absence_type=command.absence_type.code.value,
            starts_on=command.starts_on,
            ends_on=command.ends_on,
            unit=command.unit.value,
            charged_amount=charged,
        )
        blackouts = self._read.blackouts(
            employee=employee,
            starts_on=command.starts_on,
            ends_on=command.ends_on,
        )
        blackout = match_blackouts(
            blackouts=blackouts,
            period=DateRange(command.starts_on, command.ends_on),
            absence_type=command.absence_type.code,
            unit_path=employee.org_unit_path,
        )
        annual_parts = self._read.annual_parts(command.employee_id, command.starts_on.year)
        parts_count = len(annual_parts) + 1
        longest_part = max(
            [charged, *(part.charged_days for part in annual_parts)],
            default=charged,
        )
        split_min = self._decimal_constant(
            policy, "annual_split_min_longest_part_days", DEFAULT_ANNUAL_SPLIT_MIN_DAYS
        )
        split_valid = parts_count < 2 or longest_part >= split_min
        first_year_months = int(
            command.absence_type.variants.get("first_year_after_months", DEFAULT_FIRST_YEAR_MONTHS)
        )
        first_year_eligible = (
            annual_accrual.first_year_eligible
            if annual_accrual is not None
            else completed_months(employee.hire_date, command.starts_on) >= first_year_months
        )

        notice_required, notice_unit = NOTICE_POLICY.get(
            command.absence_type.code, (None, NoticeUnit.CALENDAR_DAYS)
        )
        notice_actual = self._notice_days(
            submitted_on=local_submitted,
            starts_on=command.starts_on,
            unit=notice_unit,
            employee_schedule=employee.schedule,
            calendar=calendar,
        )
        notice_satisfied = notice_required is None or notice_actual >= notice_required

        if command.document_ids and not self._read.documents_exist(
            employee.organization_id, command.document_ids
        ):
            raise ApplicationError("document_not_found", status=422)
        document_present = command.certificate_present or bool(command.document_ids)
        document_required = command.absence_type.requires_documents
        document_types = (
            (command.absence_type.document_kind,) if command.absence_type.document_kind else ()
        )
        document_missing = () if document_present or not document_required else document_types

        sick_split = self._sick_split(command, policy)
        approval_data = self._read.approval_data(
            organization_id=employee.organization_id,
            requester_employee_id=employee.employee_id,
            on_date=command.starts_on,
            absence_type=command.absence_type.code.value,
            now=command.submitted_at,
        )
        approval_chain: ApprovalChain | None = None
        approval_error: ApprovalResolutionError | None = None
        try:
            approval_chain = resolve_approval_chain(
                approval_data.requester,
                absence_type=command.absence_type.code.value,
                on_date=command.starts_on,
                people=approval_data.people,
                delegations=approval_data.delegations,
                director_id=approval_data.director_id,
                owner_id=approval_data.owner_id,
            )
        except ApprovalResolutionError as error:
            approval_error = error

        facts = self._facts(
            employee=employee,
            command=command,
            policy=policy,
            duration=duration,
            charged=charged,
            balance=balance,
            coverage=coverage,
            blackout=blackout,
            annual_parts=annual_parts,
            parts_count=parts_count,
            longest_part=longest_part,
            split_valid=split_valid,
            first_year_eligible=first_year_eligible,
            annual_accrual=annual_accrual,
            notice_required=notice_required,
            notice_actual=notice_actual,
            notice_unit=notice_unit,
            notice_satisfied=notice_satisfied,
            document_required=document_required,
            document_present=document_present,
            document_types=document_types,
            document_missing=document_missing,
            sick_split=sick_split,
            approval_data=approval_data,
            approval_chain=approval_chain,
            is_retroactive=is_retroactive,
        )
        data = RequestReadModelData(
            employee=employee,
            absence_type=command.absence_type,
            calendars={command.starts_on.year: calendar},
            balance=balance,
            absences=self._read.absences(
                employee.employee_id,
                starts_on=command.starts_on,
                ends_on=command.ends_on,
            ),
            coverage=coverage,
            blackouts=blackouts,
            annual_parts=annual_parts,
            sick_used_by_year=self._read.sick_used_by_year(
                employee.employee_id,
                tuple(range(command.starts_on.year, command.ends_on.year + 1)),
            ),
            approval=approval_data,
        )
        alternatives = self._alternatives(
            employee=employee,
            command=command,
            policy=policy,
            calendar=calendar,
            data=data,
            charged=charged,
            notice_required=notice_required,
            notice_unit=notice_unit,
            first_year_eligible=first_year_eligible,
            split_valid=split_valid,
        )
        return AssembledFacts(
            snapshot=facts,
            policy=policy,
            duration=duration,
            data=data,
            approval_chain=approval_chain,
            approval_error=approval_error,
            sick_split=sick_split,
            notice_required_days=notice_required,
            notice_actual_days=notice_actual,
            notice_unit=notice_unit,
            document_present=document_present,
            alternatives=alternatives,
        )

    def _calendar(self, organization_id: UUID, year: int) -> HolidayCalendar:
        calendar = self._read.calendar(organization_id, year)
        if calendar is None:
            raise ApplicationError("calendar_not_configured", status=422)
        return calendar

    def _duration(
        self,
        command: LeaveRequestInput,
        schedule: WorkSchedule,
        calendar: HolidayCalendar,
    ) -> ChargedDuration:
        period = DateRange(command.starts_on, command.ends_on)
        if command.absence_type.code in {
            AbsenceCode.SICK,
            AbsenceCode.UNPAID,
            AbsenceCode.MATERNITY,
            AbsenceCode.PARENTAL_PAID,
            AbsenceCode.PARENTAL_UNPAID,
        }:
            working_days = sum(1 for day in period if day.isoweekday() <= 5)
            return ChargedDuration(
                unit=command.unit,
                calendar_days=period.days,
                working_days=working_days,
                hours=Decimal("0"),
                charged_amount=Decimal(period.days),
                holiday_dates=(),
            )
        return calculate_duration(period, command.unit, schedule, calendar)

    def _balance(
        self,
        employee: EmployeeSnapshot,
        command: LeaveRequestInput,
        charged: Decimal,
    ) -> LeaveBalance | None:
        if command.absence_type.code not in BALANCE_BUCKETS:
            return None
        return self._read.balance(
            employee.employee_id,
            command.absence_type_id,
            command.starts_on.year,
        )

    def _annual_accrual(
        self,
        employee: EmployeeSnapshot,
        command: LeaveRequestInput,
        balance: LeaveBalance | None,
    ) -> AnnualAccrual | None:
        if command.absence_type.code is not AbsenceCode.ANNUAL:
            return None
        rule = self._read.annual_accrual_rule(
            employee.organization_id,
            command.absence_type_id,
            on_date=command.starts_on,
        )
        if rule is None:
            raise ApplicationError("accrual_rule_not_configured", status=422)
        as_of = max(command.starts_on, employee.hire_date)
        return calculate_annual_accrual(
            hire_date=employee.hire_date,
            as_of=as_of,
            rule=rule,
            used_days=balance.used_days if balance is not None else Decimal("0"),
            pending_days=balance.pending_days if balance is not None else Decimal("0"),
            fte=employee.fte,
        )

    def _sick_split(self, command: LeaveRequestInput, policy: PolicyDocument) -> SickSplit | None:
        if command.absence_type.code is not AbsenceCode.SICK:
            return None
        years = tuple(range(command.starts_on.year, command.ends_on.year + 1))
        used = self._read.sick_used_by_year(command.employee_id, years)
        mapping = {year: used.get(year, Decimal("0")) for year in years}
        return calculate_sick_split(
            starts_on=command.starts_on,
            ends_on=command.ends_on,
            employer_days_used_by_year=mapping,
            cap_days=self._int_constant(policy, "sick_employer_max_calendar_days_per_year", 15),
            per_episode_days=self._int_constant(
                policy, "sick_employer_first_calendar_days_per_episode", 5
            ),
        )

    def _facts(
        self,
        *,
        employee: EmployeeSnapshot,
        command: LeaveRequestInput,
        policy: PolicyDocument,
        duration: ChargedDuration,
        charged: Decimal,
        balance: LeaveBalance | None,
        coverage: CoverageContext,
        blackout: BlackoutResult,
        annual_parts: tuple[AnnualPart, ...],
        parts_count: int,
        longest_part: Decimal,
        split_valid: bool,
        first_year_eligible: bool,
        annual_accrual: AnnualAccrual | None,
        notice_required: int | None,
        notice_actual: int,
        notice_unit: NoticeUnit,
        notice_satisfied: bool,
        document_required: bool,
        document_present: bool,
        document_types: tuple[str, ...],
        document_missing: tuple[str, ...],
        sick_split: SickSplit | None,
        approval_data: ApprovalData,
        approval_chain: ApprovalChain | None,
        is_retroactive: bool,
    ) -> FactSnapshot:
        bucket = BALANCE_BUCKETS.get(command.absence_type.code, "none")
        remaining = balance.available_days if balance is not None else Decimal("0")
        balance_unit = balance.unit.value if balance is not None else command.unit.value
        covers = remaining >= charged if balance is not None else False
        if bucket == "annual" and annual_accrual is not None and balance is not None:
            # SPEC/03 caps accrued months at the leave-year entitlement (12); the per-year
            # ledger is the cap, while the calculator keeps the cumulative golden vectors.
            remaining = min(annual_accrual.available, balance.available_days)
            balance_unit = annual_accrual.unit.value
            covers = remaining >= charged
        if bucket == "none":
            covers = True
            remaining = Decimal("0")
            balance_unit = command.unit.value
        required_role = (
            "none" if approval_chain is None else self._required_role(approval_data.requester.role)
        )
        chain_ids = approval_chain.employee_ids if approval_chain is not None else ()
        current_approver = (
            select_approver(approval_chain, required_role) if approval_chain is not None else None
        )
        resolved_by = (
            approval_chain.resolved_by if approval_chain is not None else ResolvedBy.DIRECT
        )
        delegation = approval_chain.delegation if approval_chain is not None else None
        maternity_days = self._maternity_days(command.absence_type)
        parental_max = int(
            command.absence_type.variants.get(
                "max_child_age_months",
                36 if command.absence_type.code is AbsenceCode.PARENTAL_PAID else 48,
            )
        )
        annual_entitlement = (
            annual_accrual.entitlement_days
            if annual_accrual is not None
            else Decimal(str(policy.constants.get("annual_min_days", 28)))
        )
        values: dict[str, object] = {
            "request.absence_type": command.absence_type.code.value,
            "request.charged_amount": charged,
            "request.charged_unit": command.unit.value,
            "request.calendar_days": Decimal(duration.calendar_days),
            "request.working_days": Decimal(duration.working_days),
            "request.hours": duration.hours,
            "request.starts_on": command.starts_on,
            "request.ends_on": command.ends_on,
            "request.submitted_at": command.submitted_at,
            "request.is_retroactive": is_retroactive,
            "balance.bucket": bucket,
            "balance.remaining_amount": remaining,
            "balance.unit": balance_unit,
            "balance.covers_request": covers,
            "balance.shortfall_amount": max(Decimal("0"), charged - remaining),
            "coverage.requirement_configured": coverage.result.requirement_configured,
            "coverage.ok": coverage.result.ok,
            "coverage.required_staff": coverage.result.required_staff,
            "coverage.present_staff": coverage.result.present_staff,
            "coverage.shortfall": coverage.result.shortfall,
            "coverage.affected_units": tuple(
                str(unit_id) for unit_id in coverage.result.affected_units
            ),
            "blackout.active": blackout.active,
            "blackout.ids": tuple(str(blackout_id) for blackout_id in blackout.ids),
            "document.required": document_required,
            "document.present": document_present,
            "document.pending": document_required and not document_present,
            "document.types": document_types,
            "document.missing_types": document_missing,
            "notice.actual_days": notice_actual,
            "notice.required_days": notice_required,
            "notice.unit": notice_unit.value,
            "notice.satisfied": notice_satisfied,
            "notice.shortfall_days": max(0, (notice_required or 0) - notice_actual),
            "schedule.kind": employee.schedule.kind.value,
            "schedule.weekly_hours": employee.schedule.weekly_hours,
            "schedule.compatible": (
                duration.calendar_days > 0
                and (command.unit is not AbsenceUnit.HOURS or charged <= duration.hours)
            ),
            "requester.employee_id": str(employee.employee_id),
            "requester.role": approval_data.requester.role,
            "requester.org_unit_id": str(employee.org_unit_id),
            "requester.is_manager": employee.role in {"manager", "director", "hr", "owner"},
            "requester.fte": employee.fte,
            "requester.hire_date": employee.hire_date,
            "requester.tenure_months": max(
                0, completed_months(employee.hire_date, command.starts_on)
            ),
            "requester.probation_active": (
                employee.probation_end_date is not None
                and command.starts_on <= employee.probation_end_date
            ),
            "delegation.active": delegation.active if delegation is not None else False,
            "delegation.to_employee_id": (
                delegation.to_employee_id if delegation is not None else None
            ),
            "delegation.depth": delegation.depth if delegation is not None else 0,
            "approval.is_self": approval_chain.is_self if approval_chain is not None else False,
            "approval.required_role": required_role,
            "approval.chain": chain_ids,
            "approval.current_approver_id": current_approver,
            "approval.resolved_by": resolved_by.value,
            "annual.first_year_eligible": first_year_eligible,
            "annual.parts_count": parts_count,
            "annual.longest_part_days": longest_part,
            "annual.split_plan_valid": split_valid,
            "annual.entitlement_days": annual_entitlement,
            "sick.episode_days": (
                sick_split.episode_days if sick_split is not None else Decimal("0")
            ),
            "sick.employer_days_used": (
                sick_split.used_before[command.starts_on.year]
                if sick_split is not None
                else Decimal("0")
            ),
            "sick.cap_days": self._int_constant(
                policy, "sick_employer_max_calendar_days_per_year", 15
            ),
            "sick.episode_employer_days": (
                sick_split.employer_days if sick_split is not None else Decimal("0")
            ),
            "sick.cnas_days": (sick_split.cnas_days if sick_split is not None else Decimal("0")),
            "maternity.entitlement_days": maternity_days,
            "maternity.within_entitlement": charged <= maternity_days,
            "parental.within_age_limit": True,
            "parental.max_age_months": parental_max,
            "unpaid.parental_guarantee_applies": False,
            "policy.version": policy.version,
            "policy.effective_from": policy.effective_from,
            "calendar.holiday_count": len(duration.holiday_dates),
            "calendar.holiday_dates": tuple(duration.holiday_dates),
        }
        if sick_split is not None:
            values["sick.employer_days_used_by_year"] = {
                str(year): amount for year, amount in sick_split.used_before.items()
            }
        return FactSnapshot(values)

    @staticmethod
    def _required_role(requester_role: str) -> str:
        if requester_role == "hr":
            return "director"
        if requester_role in {"director", "owner"}:
            return "owner"
        return "manager"

    @staticmethod
    def _int_constant(policy: PolicyDocument, key: str, default: int) -> int:
        value = policy.constants.get(key, default)
        return int(value) if isinstance(value, (int, float, str, Decimal)) else default

    @staticmethod
    def _maternity_days(absence_type: AbsenceType) -> Decimal:
        value = absence_type.variants.get("default_days", DEFAULT_MATERNITY_DAYS)
        return Decimal(str(value))

    @staticmethod
    def _decimal_constant(policy: PolicyDocument, key: str, default: Decimal) -> Decimal:
        value = policy.constants.get(key, default)
        if value is None:
            return default
        return value if isinstance(value, Decimal) else Decimal(str(value))

    def _notice_days(
        self,
        *,
        submitted_on: date,
        starts_on: date,
        unit: NoticeUnit,
        employee_schedule: WorkSchedule,
        calendar: HolidayCalendar,
    ) -> int:
        if starts_on <= submitted_on:
            return 0
        if unit is NoticeUnit.CALENDAR_DAYS:
            return (starts_on - submitted_on).days
        cursor = submitted_on
        count = 0
        while cursor < starts_on:
            if (
                cursor.isoweekday() <= 5
                and cursor.year == calendar.year
                and calendar.is_working_day(cursor, employee_schedule)
            ):
                count += 1
            cursor += timedelta(days=1)
        return count

    def _alternatives(
        self,
        *,
        employee: EmployeeSnapshot,
        command: LeaveRequestInput,
        policy: PolicyDocument,
        calendar: HolidayCalendar,
        data: RequestReadModelData,
        charged: Decimal,
        notice_required: int | None,
        notice_unit: NoticeUnit,
        first_year_eligible: bool,
        split_valid: bool,
    ) -> AlternativesAttachment:
        if command.absence_type.code not in {
            AbsenceCode.ANNUAL,
            AbsenceCode.TIME_OFF,
            AbsenceCode.UNPAID,
        }:
            return AlternativesAttachment()
        balance_available = data.balance.available_days if data.balance is not None else None
        context = AlternativeContext(
            request=AlternativeRequest(
                employee_id=employee.employee_id,
                absence_type=command.absence_type.code,
                starts_on=command.starts_on,
                ends_on=command.ends_on,
                charged_unit=command.unit,
                charged_amount=charged,
                balance_available=balance_available,
            ),
            schedule=employee.schedule,
            calendar=calendar,
            options=AlternativeOptions(today=command.starts_on),
            coverage_requirements=data.coverage.requirements,
            coverage_employees=data.coverage.employees,
            existing_absences=data.absences,
            blackouts=self._read.blackouts(
                employee=employee,
                starts_on=command.starts_on,
                ends_on=command.starts_on + timedelta(days=90),
            ),
            unit_path=employee.org_unit_path,
            notice_days=notice_required or 0,
            notice_unit=notice_unit,
            first_year_eligible=first_year_eligible,
            split_plan_valid=split_valid,
        )
        result = generate_alternatives(context)
        return AlternativesAttachment(
            items=tuple(item.to_payload() for item in result.items),
            complete=result.complete,
            reason_code=result.reason_code,
        )
