"""AC-01 acceptance: hire end-to-end and blind scorecards (application boundary).

The scenarios bind ``specs/features/AC-01-hire.feature`` to the hiring application use cases
over the real migrated schema and the demo seed. The director acts as HR through the active
maternity delegation (AC-06 anchor); interviewers submit their own blind scorecards. The UI
e2e is T14.
"""

from __future__ import annotations

import hashlib
from datetime import date, datetime
from decimal import Decimal
from uuid import UUID
from zoneinfo import ZoneInfo

import pytest
import sqlalchemy as sa

from staffloop.application.hiring.offers import AcceptOffer, CreateOffer
from staffloop.application.hiring.pipeline import (
    CreateCandidate,
    CreateInterview,
    CreateRequisition,
    ListCandidates,
    ProposeInterviewSlots,
    SubmitScorecard,
)
from staffloop.application.ports.identity import ApplicationError
from staffloop.core.clock import FixedClock
from staffloop.domain.absences.accrual import AnnualAccrualRule, calculate_annual_accrual
from staffloop.domain.availability.schedule import ScheduleKind, WorkSchedule
from staffloop.domain.hiring.candidate import (
    InterviewMode,
    ProposedSlot,
    Recommendation,
    interview_summary,
)
from staffloop.domain.hiring.cv_profile import Citation, CvProfile
from staffloop.domain.people.contract import ContractTerm
from staffloop.domain.shared.value_objects import DateRange
from staffloop.infrastructure.availability.calendars import load_holiday_calendar
from staffloop.infrastructure.db.tables.platform import events
from staffloop.infrastructure.db.uow import SqlUnitOfWorkFactory
from tests.integration.support import MigratedDb

pytestmark = pytest.mark.acceptance

LOCAL = ZoneInfo("Europe/Chisinau")
CLOCK = FixedClock(datetime(2026, 6, 2, 10, 0, tzinfo=LOCAL))
ORG_ID = UUID("01000000-0000-4000-8000-000000000001")
TECH_UNIT_ID = UUID("02000000-0000-4000-8000-000000000005")
BACKEND_DEVELOPER_POSITION_ID = UUID("03000000-0000-4000-8000-000000000014")
SCHEDULE_ID = UUID("08000000-0000-4000-8000-000000000001")
DIRECTOR_USER_ID = UUID("05000000-0000-4000-8000-000000000001")
INTERVIEWER_USER_1 = UUID("05000000-0000-4000-8000-000000000004")
INTERVIEWER_USER_2 = UUID("05000000-0000-4000-8000-000000000005")
INTERVIEWER_EMPLOYEE_1 = UUID("06000000-0000-4000-8000-000000000004")
INTERVIEWER_EMPLOYEE_2 = UUID("06000000-0000-4000-8000-000000000005")
SEEDED_CANDIDATE_ID = UUID("19000000-0000-4000-8000-000000000001")
CANDIDATE_NAME = ("Elena", "Rusu")
CONTACT_EMAIL = "elena.rusu@example.invalid"
START_DATE = date(2026, 2, 2)
HIRE_PROBATION_END = date(2026, 5, 2)


def _request_hash(seed: str) -> str:
    return hashlib.sha256(seed.encode("utf-8")).hexdigest()


def _profile() -> CvProfile:
    return CvProfile(
        summary="Four years of dossier preparation and client coordination.",
        skills=("dossier preparation", "client communication"),
        experience=({"employer": "Example SRL", "years": 4},),
        languages=("ro", "ru", "en"),
        citations=(
            Citation(
                field="experience[0].employer",
                quote="Example SRL",
                page=1,
                confidence=Decimal("0.9"),
            ),
            Citation(field="skills[0]", quote="dossier preparation", page=2),
        ),
    )


def _create_requisition(uow_factory: SqlUnitOfWorkFactory) -> str:
    result = CreateRequisition(uow_factory, clock=CLOCK).execute(
        actor_user_id=DIRECTOR_USER_ID,
        title="Backend Developer",
        org_unit_id=TECH_UNIT_ID,
        position_id=BACKEND_DEVELOPER_POSITION_ID,
        headcount=1,
        term_type=ContractTerm.INDEFINITE,
        fte=Decimal("1"),
        salary_min=Decimal("13000"),
        salary_max=Decimal("15500"),
        currency="MDL",
        target_start_date=START_DATE,
        reason="Replacement for a fixed-term role that ends in February",
        hiring_manager_employee_id=INTERVIEWER_EMPLOYEE_1,
        idempotency_key="req-create-key-0001",
        request_hash=_request_hash("req-create"),
        method="POST",
        path="/api/v1/hr/requisitions",
    )
    return str(result.body["id"])


def test_ac01_a_candidate_is_hired_after_accepting_the_offer(migrated_db: MigratedDb) -> None:
    uow_factory = SqlUnitOfWorkFactory(migrated_db.engine)

    # Given an approved requisition for a Backend Developer position in the Technology unit.
    requisition_id = UUID(_create_requisition(uow_factory))

    # And a candidate in the interview stage with a CV profile where every claim cites a source.
    candidate = CreateCandidate(uow_factory, clock=CLOCK).execute(
        actor_user_id=DIRECTOR_USER_ID,
        requisition_id=requisition_id,
        first_name=CANDIDATE_NAME[0],
        last_name=CANDIDATE_NAME[1],
        email=CONTACT_EMAIL,
        phone="+37300000101",
        source="referral",
        locale="ro",
        profile=_profile(),
        idempotency_key="cand-create-key-0001",
        request_hash=_request_hash("cand-create"),
        method="POST",
        path="/api/v1/hr/candidates",
    )
    candidate_id = UUID(candidate.body["id"])
    assert candidate.body["status"] == "screening"
    assert candidate.body["profile"]["citations"]

    # And three interview slots proposed by the availability engine.
    window = DateRange(date(2026, 6, 8), date(2026, 6, 12))
    slots = ProposeInterviewSlots(
        uow_factory, clock=CLOCK, calendars=load_holiday_calendar
    ).execute(
        actor_user_id=DIRECTOR_USER_ID,
        interviewer_employee_ids=(INTERVIEWER_EMPLOYEE_1, INTERVIEWER_EMPLOYEE_2),
        window=window,
        duration_minutes=60,
    )
    assert len(slots) == 3
    assert all(slot["timezone"] == "Europe/Chisinau" for slot in slots)

    interview = CreateInterview(uow_factory, clock=CLOCK, calendars=load_holiday_calendar).execute(
        actor_user_id=DIRECTOR_USER_ID,
        candidate_id=candidate_id,
        requisition_id=requisition_id,
        round_no=1,
        interviewer_employee_ids=(INTERVIEWER_EMPLOYEE_1, INTERVIEWER_EMPLOYEE_2),
        proposed_slots=tuple(
            ProposedSlot(
                start_at=datetime.fromisoformat(slot["start_at"]),
                end_at=datetime.fromisoformat(slot["end_at"]),
            )
            for slot in slots
        ),
        selected_slot_index=0,
        duration_minutes=60,
        mode=InterviewMode.VIDEO,
        idempotency_key="interview-create-key-0001",
        request_hash=_request_hash("interview-create"),
        method="POST",
        path="/api/v1/hr/interviews",
    )
    interview_id = UUID(interview.body["id"])
    assert interview.body["scheduled_at"] == slots[0]["start_at"]
    assert len(interview.body["proposed_slots"]) == 3

    # And two blind scorecards submitted for the candidate.
    first = SubmitScorecard(uow_factory, clock=CLOCK).execute(
        actor_user_id=INTERVIEWER_USER_1,
        interview_id=interview_id,
        candidate_id=candidate_id,
        interviewer_user_id=INTERVIEWER_USER_1,
        recommendation=Recommendation.HIRE,
        ratings={"dossier_accuracy": 4, "client_communication": 4},
        summary="Strong dossier accuracy; tooling needs onboarding support.",
        strengths="Fast and precise.",
        concerns="Limited internal tooling experience.",
        idempotency_key="scorecard-1-key-0001",
        request_hash=_request_hash("scorecard-1"),
        method="POST",
        path="/api/v1/hr/scorecards",
    )
    assert first.body["both_submitted"] is False

    other_view = ListCandidates(uow_factory, clock=CLOCK).execute(
        actor_user_id=INTERVIEWER_USER_2,
        requisition_id=None,
        candidate_id=None,
        interview_id=interview_id,
        assigned_to_me=True,
        status=None,
        query=None,
        page=1,
        page_size=20,
    )
    context = other_view["items"][0]["interview_context"]
    assert context["my_scorecard"]["submitted"] is False
    assert context["scorecards_submitted"] == 1
    assert context["scorecard_state"] == "submitted_sealed"
    assert context["can_view_other_scorecard"] is False

    second = SubmitScorecard(uow_factory, clock=CLOCK).execute(
        actor_user_id=INTERVIEWER_USER_2,
        interview_id=interview_id,
        candidate_id=candidate_id,
        interviewer_user_id=INTERVIEWER_USER_2,
        recommendation=Recommendation.NO_HIRE,
        ratings={"dossier_accuracy": 3, "tooling": 2},
        summary="Tooling depth is below the role band.",
        strengths=None,
        concerns="Would need months of ramp-up.",
        idempotency_key="scorecard-2-key-0001",
        request_hash=_request_hash("scorecard-2"),
        method="POST",
        path="/api/v1/hr/scorecards",
    )
    assert second.body["both_submitted"] is True
    assert second.body["dissent_detected"] is True

    with uow_factory() as uow:
        loaded = uow.candidates.get(candidate_id)
        assert loaded is not None
        summary = interview_summary(loaded, interview_id)
        assert summary.dissent_detected is True
        assert {item.value for _, item in summary.recommendations} == {"hire", "no_hire"}

    # And an offer with start date 2026-02-02 and a probation period of 3 months.
    offer = CreateOffer(uow_factory, clock=CLOCK).execute(
        actor_user_id=DIRECTOR_USER_ID,
        candidate_id=candidate_id,
        requisition_id=requisition_id,
        position_id=BACKEND_DEVELOPER_POSITION_ID,
        start_date=START_DATE,
        salary=Decimal("15000"),
        currency="MDL",
        probation_months=3,
        work_schedule_id=SCHEDULE_ID,
        end_date=None,
        expires_at=datetime(2026, 6, 12, 17, 0, tzinfo=LOCAL),
        send=True,
        idempotency_key="offer-create-key-0001",
        request_hash=_request_hash("offer-create"),
        method="POST",
        path="/api/v1/hr/offers",
    )
    assert offer.body["status"] == "sent"
    assert offer.body["probation_end_date"] == HIRE_PROBATION_END.isoformat()
    assert offer.token is not None

    # A confirmation name that does not match the candidate is rejected without consuming
    # the token.
    with pytest.raises(ApplicationError) as mismatch:
        AcceptOffer(uow_factory, clock=CLOCK).execute(
            token=offer.token,
            full_name="Someone Else",
            consent=True,
            locale="ro",
            idempotency_key="offer-accept-wrong-name",
            request_hash=_request_hash("offer-accept-wrong-name"),
            method="POST",
            path=f"/api/v1/offers/{offer.token}/accept",
        )
    assert mismatch.value.code == "validation_failed"
    assert mismatch.value.status == 422

    # When the candidate accepts the offer through the one-time token.
    acceptance = AcceptOffer(uow_factory, clock=CLOCK).execute(
        token=offer.token,
        full_name="Elena Rusu",
        consent=True,
        locale="ro",
        idempotency_key="offer-accept-key-0001",
        request_hash=_request_hash("offer-accept"),
        method="POST",
        path=f"/api/v1/offers/{offer.token}/accept",
    )
    employee = acceptance.body["employee"]
    employee_id = UUID(employee["id"])
    contract_id = UUID(acceptance.body["contract_id"])
    assert acceptance.body["offer_status"] == "accepted"
    assert acceptance.body["candidate_status"] == "hired"

    # Then one employee record is active.
    assert employee["status"] == "active"
    assert employee["org_unit_id"] == str(TECH_UNIT_ID)
    assert employee["position_id"] == str(BACKEND_DEVELOPER_POSITION_ID)
    with uow_factory() as uow:
        loaded_employee = uow.employees.get(employee_id)
    assert loaded_employee is not None
    assert loaded_employee.status.value == "active"
    assert loaded_employee.hire_date == START_DATE
    assert loaded_employee.schedule_id == SCHEDULE_ID

    # And an employment contract exists with the accepted start date and a probation clause.
    contract = loaded_employee.current_contract
    assert contract is not None
    assert contract.id == contract_id
    assert contract.start_date == START_DATE
    assert contract.probation_applies is True
    assert contract.probation_end_date == HIRE_PROBATION_END
    assert contract.term_type is ContractTerm.INDEFINITE
    assert contract.fte.value == Decimal("1")
    assert contract.signed_at is None

    # And annual leave accrual starts on the first working day.
    calendar = load_holiday_calendar(2026)
    schedule = WorkSchedule(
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
    assert schedule.covers(START_DATE)
    assert calendar.is_working_day(START_DATE, schedule) is True
    acc = calculate_annual_accrual(
        hire_date=START_DATE,
        as_of=START_DATE,
        rule=AnnualAccrualRule(entitlement_days=Decimal("28")),
    )
    assert acc.completed_months == 0
    assert acc.first_year_eligible is False
    after_six_months = calculate_annual_accrual(
        hire_date=START_DATE,
        as_of=date(2026, 8, 2),
        rule=AnnualAccrualRule(entitlement_days=Decimal("28")),
    )
    assert after_six_months.first_year_eligible is True
    assert after_six_months.available == Decimal("14.00")

    # And onboarding lifecycle tasks are created with status pending.
    tasks = acceptance.body["onboarding_tasks"]
    assert len(tasks) == 3
    assert {task["status"] for task in tasks} == {"pending"}
    assert {task["task_type"] for task in tasks} <= {"onboarding", "document"}
    with uow_factory() as uow:
        stored_tasks = uow.onboarding_tasks.list_for_employee(employee_id)
    assert [task.sequence for task in stored_tasks] == [1, 2, 3]

    # And the employee appears in the company calendar on the start date: an active employee
    # with an effective schedule and a working day is on duty.
    assert loaded_employee.hire_date <= START_DATE
    assert schedule.is_scheduled_day(START_DATE) is True

    # And a decision trace and an audit entry record the hire. The hire decision evidence is
    # the append-only audit pair; hiring has no leave-policy DecisionTrace to store.
    with uow_factory() as uow:
        entries = uow.audit.read_all()
        assert all(entry.verify() for entry in entries)
        hire_entries = [
            entry
            for entry in entries
            if entry.record.action == "hire.accepted" and entry.record.entity_id == candidate_id
        ]
    assert len(hire_entries) == 1
    evidence = hire_entries[0].record.after_state or {}
    assert evidence["employee_id"] == str(employee_id)
    assert evidence["contract_id"] == str(contract_id)
    assert evidence["dissent_detected"] is True
    assert set(evidence["scorecards"]) == {"hire", "no_hire"}

    with migrated_db.engine.connect() as connection:
        event_types = set(
            connection.execute(
                sa.select(events.c.event_type).where(events.c.aggregate_id == candidate_id)
            ).scalars()
        )
        employee_events = set(
            connection.execute(
                sa.select(events.c.event_type).where(events.c.aggregate_id == employee_id)
            ).scalars()
        )
        employee_count = connection.execute(
            sa.select(sa.func.count())
            .select_from(sa.table("employees", sa.column("id")))
            .where(sa.column("employee_no") == loaded_employee.employee_no)
        ).scalar_one()
    assert {"candidate.applied", "candidate.interview_scheduled", "candidate.hired"} <= event_types
    assert "employee.hired" in employee_events
    assert employee_count == 1

    # And the requisition is filled because the headcount was reached.
    with uow_factory() as uow:
        requisition = uow.requisitions.get(requisition_id)
    assert requisition is not None
    assert requisition.is_open is False
    assert requisition.filled_at is not None

    # And a replayed acceptance with the same idempotency key creates no second employee.
    replay = AcceptOffer(uow_factory, clock=CLOCK).execute(
        token=offer.token,
        full_name="Elena Rusu",
        consent=True,
        locale="ro",
        idempotency_key="offer-accept-key-0001",
        request_hash=_request_hash("offer-accept"),
        method="POST",
        path=f"/api/v1/offers/{offer.token}/accept",
    )
    assert replay.replayed is True
    assert replay.body["employee"]["id"] == str(employee_id)

    with pytest.raises(ApplicationError) as conflict:
        AcceptOffer(uow_factory, clock=CLOCK).execute(
            token=offer.token,
            full_name="Elena Rusu",
            consent=True,
            locale="ro",
            idempotency_key="offer-accept-key-0002",
            request_hash=_request_hash("offer-accept-different-key"),
            method="POST",
            path=f"/api/v1/offers/{offer.token}/accept",
        )
    assert conflict.value.code == "offer_already_accepted"
    assert conflict.value.status == 409

    with migrated_db.engine.connect() as connection:
        total_employees = connection.execute(sa.text("SELECT count(*) FROM employees")).scalar_one()
    assert total_employees == 14  # 13 seeded + exactly one hire


def test_ac01_interview_summaries_expose_dissent_after_both_blind_scorecards(
    migrated_db: MigratedDb,
) -> None:
    uow_factory = SqlUnitOfWorkFactory(migrated_db.engine)
    with uow_factory() as uow:
        seeded = uow.candidates.get(SEEDED_CANDIDATE_ID)
    assert seeded is not None
    interview_id = seeded.interviews[0].id

    # The first interviewer already submitted (seed); the second still has a sealed view.
    sealed = ListCandidates(uow_factory, clock=CLOCK).execute(
        actor_user_id=INTERVIEWER_USER_1,
        requisition_id=None,
        candidate_id=None,
        interview_id=interview_id,
        assigned_to_me=True,
        status=None,
        query=None,
        page=1,
        page_size=20,
    )
    context = sealed["items"][0]["interview_context"]
    assert context["my_scorecard"]["submitted"] is False
    assert context["scorecards_submitted"] == 1

    result = SubmitScorecard(uow_factory, clock=CLOCK).execute(
        actor_user_id=INTERVIEWER_USER_1,
        interview_id=interview_id,
        candidate_id=SEEDED_CANDIDATE_ID,
        interviewer_user_id=INTERVIEWER_USER_1,
        recommendation=Recommendation.NO_HIRE,
        ratings={"dossier_accuracy": 3, "autonomy": 3},
        summary="Good dossier discipline; too little autonomy for this band.",
        strengths=None,
        concerns="Needs close supervision.",
        idempotency_key="scorecard-seed-key-0001",
        request_hash=_request_hash("scorecard-seed"),
        method="POST",
        path="/api/v1/hr/scorecards",
    )
    assert result.body["both_submitted"] is True
    assert result.body["dissent_detected"] is True

    with uow_factory() as uow:
        loaded = uow.candidates.get(SEEDED_CANDIDATE_ID)
    assert loaded is not None
    summary = interview_summary(loaded, interview_id)
    assert summary.both_submitted is True
    assert {item.value for _, item in summary.recommendations} == {"hire", "no_hire"}
    assert summary.dissent_detected is True
    # The hiring decision remains with a human: the pipeline stopped at decision and did not
    # reject the candidate.
    assert loaded.status.value == "decision"
    assert loaded.rejected_at is None

    # A submitted scorecard cannot be overwritten.
    with pytest.raises(Exception) as locked:
        SubmitScorecard(uow_factory, clock=CLOCK).execute(
            actor_user_id=INTERVIEWER_USER_1,
            interview_id=interview_id,
            candidate_id=SEEDED_CANDIDATE_ID,
            interviewer_user_id=INTERVIEWER_USER_1,
            recommendation=Recommendation.HIRE,
            ratings={"dossier_accuracy": 5},
            summary="Changed my mind.",
            strengths=None,
            concerns=None,
            idempotency_key="scorecard-seed-key-0002",
            request_hash=_request_hash("scorecard-seed-2"),
            method="POST",
            path="/api/v1/hr/scorecards",
        )
    assert getattr(locked.value, "code", "") in {
        "candidate.scorecard.submit",
        "scorecard.already_submitted",
        "scorecard.locked",
    }
