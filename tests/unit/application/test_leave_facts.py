"""Fact assembler: AC-02 auto threshold, AC-03 conflict facts, AC-14 sick split (T06)."""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import date, datetime
from decimal import Decimal
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

import pytest

from staffloop.application.absences.facts import LeaveFactsAssembler, LeaveRequestInput
from staffloop.application.absences.ports import (
    AnnualPart,
    ApprovalData,
    CoverageContext,
    EmployeeSnapshot,
)
from staffloop.application.absences.workflow import _WorkflowUseCase
from staffloop.application.ports.identity import ApplicationError
from staffloop.domain.absences.absence_type import ABSENCE_TYPES, AbsenceCode, AbsenceUnit
from staffloop.domain.absences.accrual import AnnualAccrualRule
from staffloop.domain.absences.balance import LeaveBalance
from staffloop.domain.availability.calendar import HolidayCalendar
from staffloop.domain.availability.coverage import CoverageResult
from staffloop.domain.availability.schedule import ScheduleKind, WorkSchedule
from staffloop.domain.policy.approval import Person, Requester
from staffloop.domain.policy.engine import EvaluationRequest, evaluate_policy
from staffloop.infrastructure.policy.files import load_policy_documents

CHISINAU = ZoneInfo("Europe/Chisinau")
NOW = datetime(2026, 3, 2, 10, 0, tzinfo=CHISINAU)
ORG_ID = UUID("01000000-0000-4000-8000-000000000001")
UNIT_ID = UUID("02000000-0000-4000-8000-000000000003")
EMPLOYEE_ID = UUID("06000000-0000-4000-8000-000000000005")
MANAGER_ID = UUID("06000000-0000-4000-8000-000000000004")
DIRECTOR_ID = UUID("06000000-0000-4000-8000-000000000001")
OWNER_ID = UUID("06000000-0000-4000-8000-000000000014")
USER_ID = UUID("05000000-0000-4000-8000-000000000005")
MANAGER_USER_ID = UUID("05000000-0000-4000-8000-000000000004")
DIRECTOR_USER_ID = UUID("05000000-0000-4000-8000-000000000001")
OWNER_USER_ID = UUID("05000000-0000-4000-8000-000000000014")
ANNUAL_TYPE_ID = UUID("0a000000-0000-4000-8000-000000000001")
SICK_TYPE_ID = UUID("0a000000-0000-4000-8000-000000000002")
SCHEDULE_ID = UUID("08000000-0000-4000-8000-000000000001")
POLICIES = load_policy_documents()
V1 = next(document for document in POLICIES if document.version == 1)

pytestmark = pytest.mark.unit


def calendar(year: int) -> HolidayCalendar:
    return HolidayCalendar(
        id=uuid4(),
        country_code="MD",
        year=year,
        version=f"md-{year}.1",
        fixed_dates=frozenset(
            {
                date(year, 1, 1),
                date(year, 1, 7),
                date(year, 1, 8),
                date(year, 3, 8),
                date(year, 5, 1),
                date(year, 5, 9),
                date(year, 8, 27),
                date(year, 12, 25),
            }
        ),
        is_partial=True,
    )


SCHEDULE = WorkSchedule(
    id=SCHEDULE_ID,
    code="SCH-STD-5-2",
    kind=ScheduleKind.WEEKLY,
    timezone="Europe/Chisinau",
    effective_from=date(2026, 1, 1),
    effective_to=None,
    weekly_hours=Decimal("40"),
    daily_hours=Decimal("8"),
    workdays=(1, 2, 3, 4, 5),
    break_minutes=60,
    fte=Decimal("1"),
)

EMPLOYEE = EmployeeSnapshot(
    employee_id=EMPLOYEE_ID,
    user_id=USER_ID,
    organization_id=ORG_ID,
    org_unit_id=UNIT_ID,
    org_unit_path=(UUID("02000000-0000-4000-8000-000000000001"), UNIT_ID),
    role="employee",
    status="active",
    hire_date=date(2020, 1, 20),
    probation_end_date=None,
    fte=Decimal("1"),
    manager_employee_id=MANAGER_ID,
    contract_starts_on=date(2020, 1, 20),
    contract_ends_on=None,
    last_working_day=None,
    schedule=SCHEDULE,
)

APPROVAL = ApprovalData(
    requester=Requester(
        employee_id=str(EMPLOYEE_ID),
        role="employee",
        manager_id=str(MANAGER_ID),
        org_unit_id=str(UNIT_ID),
    ),
    people={
        str(MANAGER_ID): Person(id=str(MANAGER_ID), role="manager"),
        str(DIRECTOR_ID): Person(id=str(DIRECTOR_ID), role="director"),
        str(OWNER_ID): Person(id=str(OWNER_ID), role="owner"),
    },
    delegations=(),
    director_id=str(DIRECTOR_ID),
    owner_id=str(OWNER_ID),
    employee_user_ids={
        str(EMPLOYEE_ID): USER_ID,
        str(MANAGER_ID): MANAGER_USER_ID,
        str(DIRECTOR_ID): DIRECTOR_USER_ID,
        str(OWNER_ID): OWNER_USER_ID,
    },
)


@dataclass
class FakeReadModel:
    coverage_ok: bool = True
    balance_days: Decimal = Decimal("10")
    annual_part_rows: tuple[AnnualPart, ...] = ()
    sick_used: dict[int, Decimal] = field(default_factory=dict)
    employee: EmployeeSnapshot = EMPLOYEE
    approval: ApprovalData = APPROVAL

    def employee_snapshot(self, employee_id: UUID, *, on_date: date):
        return self.employee

    def absence_type(self, organization_id: UUID, absence_type_id: UUID):
        return ABSENCE_TYPES[AbsenceCode.ANNUAL]

    def employee_for_user(self, user_id: UUID):
        return EMPLOYEE_ID

    def user_locale(self, user_id: UUID) -> str:
        return "ru"

    def calendar(self, organization_id: UUID, year: int):
        return calendar(year)

    def balance(self, employee_id: UUID, absence_type_id: UUID, period_year: int):
        return LeaveBalance.grant(
            balance_id=uuid4(),
            organization_id=ORG_ID,
            employee_id=EMPLOYEE_ID,
            absence_type_id=absence_type_id,
            period_year=period_year,
            unit=AbsenceUnit.CALENDAR_DAYS,
            entitlement_days=Decimal("28"),
            pending_days=Decimal("28") - self.balance_days,
        )

    def annual_accrual_rule(self, organization_id: UUID, absence_type_id: UUID, *, on_date: date):
        return AnnualAccrualRule(entitlement_days=Decimal("28"))

    def absences(self, employee_id: UUID, *, starts_on: date, ends_on: date):
        return ()

    def coverage(
        self,
        *,
        employee,
        calendar,
        absence_type,
        starts_on,
        ends_on,
        unit,
        charged_amount,
    ) -> CoverageContext:
        return CoverageContext(
            requirements=(),
            employees=(),
            absences=(),
            result=CoverageResult(
                requirement_configured=True,
                ok=self.coverage_ok,
                required_staff=2,
                present_staff=3 if self.coverage_ok else 1,
                shortfall=0 if self.coverage_ok else 1,
                required_fte=Decimal("2"),
                present_fte=Decimal("2"),
                shortfall_fte=Decimal("0"),
                affected_units=(),
                checks=(),
                soft_alerts=(),
            ),
        )

    def blackouts(self, *, employee, starts_on, ends_on):
        return ()

    def annual_parts(self, employee_id: UUID, year: int):
        return self.annual_part_rows

    def sick_used_by_year(self, employee_id: UUID, years):
        return {year: self.sick_used.get(year, Decimal("0")) for year in years}

    def approval_data(self, *, organization_id, requester_employee_id, on_date, absence_type, now):
        return self.approval


def assemble(model: FakeReadModel, **overrides: object):
    values: dict[str, object] = {
        "request_id": uuid4(),
        "employee_id": EMPLOYEE_ID,
        "requester_user_id": USER_ID,
        "absence_type_id": ANNUAL_TYPE_ID,
        "absence_type": ABSENCE_TYPES[AbsenceCode.ANNUAL],
        "starts_on": date(2026, 3, 16),
        "ends_on": date(2026, 3, 18),
        "unit": AbsenceUnit.CALENDAR_DAYS,
        "submitted_at": NOW,
    }
    values.update(overrides)
    return LeaveFactsAssembler(model).assemble(
        LeaveRequestInput(**values),  # type: ignore[arg-type]
        policy_documents=POLICIES,
    )


def evaluate(assembled, *, starts_on: date = date(2026, 3, 16)):
    assert assembled.approval_chain is not None
    return evaluate_policy(
        assembled.policy,
        EvaluationRequest(
            trace_id=uuid4(),
            request_id=uuid4(),
            actor_id=str(EMPLOYEE_ID),
            correlation_id=str(uuid4()),
            evaluated_at=NOW,
            starts_on=starts_on,
            facts=assembled.snapshot,
            approval=assembled.approval_chain,
            requester_employee_id=str(EMPLOYEE_ID),
            alternatives=assembled.alternatives,
        ),
    )


def test_three_day_annual_leave_is_auto_approved() -> None:
    assembled = assemble(FakeReadModel())

    trace = evaluate(assembled)

    assert trace.outcome.value == "auto_approve"
    assert trace.request_status.value == "auto_approved"
    assert assembled.policy.version == 1
    assert assembled.snapshot.value("balance.remaining_amount") == Decimal("10")
    assert assembled.snapshot.value("annual.entitlement_days") == Decimal("28")
    assert assembled.snapshot.value("request.charged_amount") == Decimal("3")
    assert trace.veto.state.value == "open"
    assert trace.veto.eligible is True


def test_four_day_annual_leave_routes_to_the_manager() -> None:
    assembled = assemble(FakeReadModel(), ends_on=date(2026, 3, 19))

    trace = evaluate(assembled, starts_on=date(2026, 3, 16))

    assert trace.request_status.value == "pending_manager"
    assert trace.matched_rule_id == "leave_approval@1:annual_manager"
    assert trace.approver_selector.current_approver_id == str(MANAGER_ID)


def test_coverage_conflict_attaches_ranked_alternatives() -> None:
    assembled = assemble(FakeReadModel(coverage_ok=False))

    trace = evaluate(assembled)

    assert trace.request_status.value == "pending_manager"
    assert trace.matched_rule_id == "leave_approval@1:conflict_coverage"
    assert trace.alternatives.items
    assert all(item["rank"] in {1, 2, 3} for item in trace.alternatives.items)
    assert [item["rank"] for item in trace.alternatives.items] == sorted(
        item["rank"] for item in trace.alternatives.items
    )


def test_insufficient_balance_is_rejected() -> None:
    assembled = assemble(FakeReadModel(balance_days=Decimal("1")))

    trace = evaluate(assembled)

    assert trace.request_status.value == "rejected"
    assert trace.matched_rule_id == "leave_approval@1:balance"


def test_sick_episode_is_record_only_and_splits_five_days() -> None:
    assembled = assemble(
        FakeReadModel(),
        absence_type_id=SICK_TYPE_ID,
        absence_type=ABSENCE_TYPES[AbsenceCode.SICK],
        starts_on=date(2026, 3, 2),
        ends_on=date(2026, 3, 6),
        certificate_present=True,
        submitted_at=datetime(2026, 3, 1, 10, 0, tzinfo=CHISINAU),
    )

    trace = evaluate(assembled, starts_on=date(2026, 3, 2))

    assert trace.outcome.value == "record_only"
    assert trace.request_status.value == "recorded"
    assert assembled.sick_split is not None
    assert assembled.sick_split.employer_days == Decimal("5")
    assert assembled.sick_split.cnas_days == Decimal("0")
    assert assembled.snapshot.value("sick.episode_days") == Decimal("5")


def test_sick_cap_uses_the_fifteen_day_year_limit() -> None:
    assembled = assemble(
        FakeReadModel(sick_used={2026: Decimal("13")}),
        absence_type_id=SICK_TYPE_ID,
        absence_type=ABSENCE_TYPES[AbsenceCode.SICK],
        starts_on=date(2026, 9, 7),
        ends_on=date(2026, 9, 11),
        certificate_present=True,
        submitted_at=datetime(2026, 9, 6, 10, 0, tzinfo=CHISINAU),
    )

    assert assembled.sick_split is not None
    assert assembled.sick_split.employer_days == Decimal("2")
    assert assembled.sick_split.cnas_days == Decimal("3")


def test_sick_episode_crossing_the_year_restarts_the_cap() -> None:
    assembled = assemble(
        FakeReadModel(sick_used={2026: Decimal("15")}),
        absence_type_id=SICK_TYPE_ID,
        absence_type=ABSENCE_TYPES[AbsenceCode.SICK],
        starts_on=date(2026, 12, 29),
        ends_on=date(2027, 1, 2),
        certificate_present=True,
        submitted_at=datetime(2026, 12, 28, 10, 0, tzinfo=CHISINAU),
    )

    assert assembled.sick_split is not None
    segments = assembled.sick_split.segments
    assert all(segment.payer.value == "cnas" for segment in segments if segment.year == 2026)
    assert all(segment.payer.value == "employer" for segment in segments if segment.year == 2027)


def test_missing_calendar_fails_closed() -> None:
    @dataclass
    class NoCalendar(FakeReadModel):
        def calendar(self, organization_id: UUID, year: int):
            return None

    try:
        assemble(NoCalendar())
    except Exception as error:  # noqa: BLE001 - the typed error is asserted by code
        assert getattr(error, "code", None) == "calendar_not_configured"
    else:  # pragma: no cover - the assertion above owns the behaviour
        raise AssertionError("missing calendar must fail closed")


def test_workflow_correlation_accepts_a_uuid_or_a_header_string() -> None:
    correlation = uuid4()
    assert _WorkflowUseCase._correlation(correlation) == correlation
    assert _WorkflowUseCase._correlation(str(correlation)) == correlation
    assert isinstance(_WorkflowUseCase._correlation(None), UUID)


def test_annual_accrual_gate_rejects_the_fifth_month_and_zeroes_the_balance() -> None:
    employee = replace(EMPLOYEE, hire_date=date(2026, 1, 15))
    assembled = assemble(
        FakeReadModel(balance_days=Decimal("28"), employee=employee),
        starts_on=date(2026, 6, 15),
        ends_on=date(2026, 6, 24),
    )

    trace = evaluate(assembled, starts_on=date(2026, 6, 15))

    assert trace.request_status.value == "rejected"
    assert trace.matched_rule_id == "leave_approval@1:annual_first_year"
    assert assembled.snapshot.value("annual.first_year_eligible") is False
    assert assembled.snapshot.value("balance.remaining_amount") == Decimal("0.00")
    assert assembled.snapshot.value("requester.tenure_months") == 5


def test_annual_accrual_at_six_months_grants_fourteen_days() -> None:
    employee = replace(EMPLOYEE, hire_date=date(2026, 1, 15))
    assembled = assemble(
        FakeReadModel(balance_days=Decimal("28"), employee=employee),
        starts_on=date(2026, 7, 15),
        ends_on=date(2026, 7, 24),
    )

    assert assembled.snapshot.value("annual.first_year_eligible") is True
    assert assembled.snapshot.value("annual.entitlement_days") == Decimal("28")
    assert assembled.snapshot.value("balance.remaining_amount") == Decimal("14.00")
    assert assembled.snapshot.value("requester.tenure_months") == 6


def test_annual_accrual_is_not_prorated_by_fte_when_the_rule_says_false() -> None:
    employee = replace(EMPLOYEE, hire_date=date(2026, 1, 15), fte=Decimal("0.5"))
    assembled = assemble(
        FakeReadModel(balance_days=Decimal("28"), employee=employee),
        starts_on=date(2026, 7, 15),
        ends_on=date(2026, 7, 24),
    )

    assert assembled.snapshot.value("balance.remaining_amount") == Decimal("14.00")


def test_missing_annual_accrual_rule_fails_closed() -> None:
    @dataclass
    class NoAccrualRule(FakeReadModel):
        def annual_accrual_rule(
            self, organization_id: UUID, absence_type_id: UUID, *, on_date: date
        ):
            return None

    with pytest.raises(ApplicationError) as error:
        assemble(NoAccrualRule())

    assert error.value.code == "accrual_rule_not_configured"
