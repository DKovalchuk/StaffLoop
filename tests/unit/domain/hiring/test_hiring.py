"""Unit tests for the hiring domain (T08, AC-01).

Covers the requisition, candidate/interview/scorecard, offer and onboarding invariants:
three ranked slots, blind scorecards, dissent after both submissions, the one-time offer
acceptance, and the absence of an automatic rejection path.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from uuid import UUID, uuid4

import pytest

from staffloop.domain.hiring.candidate import (
    Candidate,
    CandidateStatus,
    Interview,
    InterviewMode,
    ProposedSlot,
    Recommendation,
    Scorecard,
    ScorecardState,
    interview_summary,
)
from staffloop.domain.hiring.cv_profile import Citation, CvProfile
from staffloop.domain.hiring.offer import Offer, OfferStatus
from staffloop.domain.hiring.onboarding import (
    ONBOARDING_CHECKLIST,
    LifecycleTaskStatus,
    OnboardingTask,
)
from staffloop.domain.hiring.requisition import Requisition
from staffloop.domain.hiring.scoring import (
    CRITERION_KEYS,
    SCORECARD_CRITERIA,
    scorecard_content_hash,
)
from staffloop.domain.people.contract import ContractTerm
from staffloop.domain.shared.errors import InvalidTransition, InvariantViolation
from staffloop.domain.shared.value_objects import Fte, Money

pytestmark = pytest.mark.unit

ORG = UUID("01000000-0000-4000-8000-000000000001")
REQ = UUID("18000000-0000-4000-8000-000000000001")
UNIT = UUID("02000000-0000-4000-8000-000000000004")
MANAGER = UUID("06000000-0000-4000-8000-000000000004")
HR_USER = UUID("05000000-0000-4000-8000-000000000004")
INTERVIEWER_USER_1 = UUID("05000000-0000-4000-8000-000000000005")
INTERVIEWER_USER_2 = UUID("05000000-0000-4000-8000-000000000004")
INTERVIEWER_1 = UUID("06000000-0000-4000-8000-000000000005")
INTERVIEWER_2 = UUID("06000000-0000-4000-8000-000000000004")
NOW = datetime(2026, 12, 12, 9, 0, tzinfo=UTC)


def _slots() -> tuple[ProposedSlot, ...]:
    start = datetime(2027, 1, 11, 9, 0, tzinfo=UTC)
    return tuple(
        ProposedSlot(
            start_at=start + timedelta(days=index),
            end_at=start + timedelta(days=index, hours=1),
        )
        for index in range(3)
    )


def _interview(candidate: Candidate, *, round_no: int = 1) -> Interview:
    return Interview(
        id=uuid4(),
        organization_id=ORG,
        candidate_id=candidate.id,
        requisition_id=REQ,
        round=round_no,
        duration_minutes=60,
        mode=InterviewMode.VIDEO,
        interviewer_employee_ids=(INTERVIEWER_1, INTERVIEWER_2),
        proposed_slots=_slots(),
        scheduled_at=_slots()[0].start_at,
    )


def _candidate(profile: CvProfile | None = None) -> Candidate:
    return Candidate.apply(
        candidate_id=uuid4(),
        organization_id=ORG,
        requisition_id=REQ,
        first_name="Alexandru",
        last_name="Ursu",
        email="alexandru.ursu@example.invalid",
        source="referral",
        applied_at=NOW,
        profile=profile,
    )


def _cited_profile() -> CvProfile:
    return CvProfile(
        summary="Four years of dossier preparation.",
        skills=("dossier preparation", "client communication"),
        experience=({"employer": "Example SRL", "years": 4},),
        citations=(
            Citation(field="skills[0]", quote="dossier preparation", page=1),
            Citation(field="experience[0].employer", quote="Example SRL", page=2),
        ),
    )


def _scheduled_candidate() -> tuple[Candidate, Interview]:
    candidate = _candidate(_cited_profile())
    interview = _interview(candidate)
    candidate.schedule_interview(interview, now=NOW)
    return candidate, interview


def _submit(
    candidate: Candidate,
    interview: Interview,
    *,
    user: UUID,
    employee: UUID,
    recommendation: Recommendation,
) -> Scorecard:
    return candidate.submit_scorecard(
        scorecard_id=uuid4(),
        interview_id=interview.id,
        interviewer_user_id=user,
        interviewer_employee_id=employee,
        recommendation=recommendation,
        ratings={"dossier_accuracy": 4, "client_communication": 3},
        summary="Clear evidence.",
        now=NOW,
    )


# --------------------------------------------------------------------------- CV profile


def test_cv_profile_round_trips_with_citations() -> None:
    profile = _cited_profile()

    assert profile.requires_human_review is True
    assert profile.is_manual is False
    assert profile.cited_fields == ("skills[0]", "experience[0].employer")
    payload = profile.to_payload()
    assert payload["requires_human_review"] is True
    assert CvProfile.from_payload(payload) == profile


def test_cv_profile_without_citations_is_manual() -> None:
    profile = CvProfile(summary="Manual entry", skills=("tooling",))

    assert profile.is_manual is True
    assert profile.to_payload()["citations"] == []


def test_cv_profile_rejects_duplicate_citations() -> None:
    with pytest.raises(InvariantViolation, match="cv_profile.citation.duplicate"):
        CvProfile(
            summary="x",
            citations=(
                Citation(field="skills[0]", quote="a", page=1),
                Citation(field="skills[0]", quote="b", page=1),
            ),
        )


@pytest.mark.parametrize("confidence", [Decimal("-0.1"), Decimal("1.1"), Decimal("NaN")])
def test_cv_profile_rejects_invalid_confidence(confidence: Decimal) -> None:
    with pytest.raises(InvariantViolation, match="cv_profile.citation.confidence.invalid"):
        Citation(field="skills[0]", quote="a", confidence=confidence)


def test_cv_profile_rejects_non_positive_page() -> None:
    with pytest.raises(InvariantViolation, match="cv_profile.citation.page.invalid"):
        Citation(field="skills[0]", quote="a", page=0)


def test_cv_profile_requires_human_review() -> None:
    with pytest.raises(InvariantViolation, match="cv_profile.human_review.required"):
        CvProfile(summary="x", requires_human_review=False)


# --------------------------------------------------------------------------- requisition


def _requisition() -> Requisition:
    return Requisition.open(
        requisition_id=REQ,
        organization_id=ORG,
        org_unit_id=UNIT,
        code="VAC-2026-001",
        title="Document Specialist",
        headcount=1,
        term_type=ContractTerm.FIXED_TERM,
        fte=Fte(Decimal("1")),
        salary_min=Money(amount=Decimal("13000")),
        salary_max=Money(amount=Decimal("15500")),
        reason="Replacement for a fixed-term role",
        hiring_manager_employee_id=MANAGER,
        requested_by_user_id=HR_USER,
        target_start_date=date(2027, 2, 1),
        now=NOW,
        approved_by_user_id=HR_USER,
    )


def test_requisition_opens_and_fills() -> None:
    requisition = _requisition()
    assert requisition.is_open is True
    assert requisition.pull_events()[-1].event_type == "requisition.opened"

    requisition.fill(now=NOW + timedelta(days=1))

    assert requisition.is_open is False
    assert requisition.filled_at is not None
    assert requisition.closed_at is not None
    assert requisition.pull_events()[-1].event_type == "requisition.filled"


def test_requisition_close_without_hire_leaves_filled_null() -> None:
    requisition = _requisition()
    requisition.close(now=NOW)
    assert requisition.filled_at is None
    assert requisition.is_open is False


def test_requisition_cannot_fill_twice() -> None:
    requisition = _requisition()
    requisition.fill(now=NOW)
    with pytest.raises(InvalidTransition):
        requisition.fill(now=NOW)


def test_requisition_rejects_inverted_salary_range() -> None:
    with pytest.raises(InvariantViolation, match="requisition.salary_range.inverted"):
        Requisition.open(
            requisition_id=REQ,
            organization_id=ORG,
            org_unit_id=UNIT,
            code="VAC-2026-001",
            title="Document Specialist",
            headcount=1,
            term_type=ContractTerm.INDEFINITE,
            fte=Fte(Decimal("1")),
            salary_min=Money(amount=Decimal("20000")),
            salary_max=Money(amount=Decimal("10000")),
            reason="Replacement for a fixed-term role",
            hiring_manager_employee_id=MANAGER,
            requested_by_user_id=HR_USER,
            target_start_date=date(2027, 2, 1),
            now=NOW,
        )


# --------------------------------------------------------------------------- candidate


def test_new_candidate_starts_applied_and_records_the_event() -> None:
    candidate = _candidate()

    assert candidate.status is CandidateStatus.APPLIED
    assert candidate.pull_events()[-1].event_type == "candidate.applied"


def test_manual_profile_advances_to_screening() -> None:
    candidate = _candidate(_cited_profile())

    assert candidate.status is CandidateStatus.SCREENING
    events = [event.event_type for event in candidate.pull_events()]
    assert events == ["candidate.applied", "candidate.screened"]


def test_profile_can_be_attached_with_advance() -> None:
    candidate = _candidate()
    candidate.pull_events()
    candidate.attach_profile(CvProfile(summary="Manual"), now=NOW, advance=True)

    assert candidate.status is CandidateStatus.SCREENING
    assert candidate.pull_events()[-1].event_type == "candidate.screened"


def test_interview_requires_screening_status() -> None:
    candidate = _candidate()
    interview = _interview(candidate)

    with pytest.raises(InvalidTransition, match="candidate.interview.schedule"):
        candidate.schedule_interview(interview, now=NOW)


def test_interview_requires_exactly_three_slots() -> None:
    with pytest.raises(InvariantViolation, match="interview.slots.three_required"):
        Interview(
            id=uuid4(),
            organization_id=ORG,
            candidate_id=uuid4(),
            requisition_id=REQ,
            round=1,
            duration_minutes=60,
            mode=InterviewMode.VIDEO,
            interviewer_employee_ids=(INTERVIEWER_1, INTERVIEWER_2),
            proposed_slots=_slots()[:2],
        )


def test_schedule_interview_moves_to_interview_stage() -> None:
    candidate, interview = _scheduled_candidate()

    assert candidate.status is CandidateStatus.INTERVIEW
    assert interview.selected_slot_index == 0
    events = [event.event_type for event in candidate.pull_events()]
    assert "candidate.interview_scheduled" in events
    assert "interview.scheduled" in events


def test_slot_index_tracks_the_scheduled_start() -> None:
    candidate = _candidate(_cited_profile())
    interview = _interview(candidate)
    interview = Interview(
        id=interview.id,
        organization_id=ORG,
        candidate_id=candidate.id,
        requisition_id=REQ,
        round=1,
        duration_minutes=60,
        mode=InterviewMode.VIDEO,
        interviewer_employee_ids=(INTERVIEWER_1, INTERVIEWER_2),
        proposed_slots=interview.proposed_slots,
        scheduled_at=interview.proposed_slots[2].start_at,
    )
    candidate.schedule_interview(interview, now=NOW)

    assert interview.selected_slot_index == 2


def test_scorecard_is_blind_and_hidden_until_both_submit() -> None:
    candidate, interview = _scheduled_candidate()
    first = _submit(
        candidate,
        interview,
        user=INTERVIEWER_USER_1,
        employee=INTERVIEWER_1,
        recommendation=Recommendation.HIRE,
    )
    assert first.submitted_at == NOW
    assert first.is_blind is True
    assert first.content_hash is not None

    visible_to_other = candidate.visible_scorecards(interview.id, viewer_user_id=INTERVIEWER_USER_2)
    summary = interview_summary(candidate, interview.id)
    assert visible_to_other == ()
    assert summary.both_submitted is False
    assert summary.recommendations == ()
    assert summary.state is ScorecardState.SUBMITTED_SEALED
    assert candidate.status is CandidateStatus.INTERVIEW


def test_second_scorecard_reveals_dissent_and_closes_interviews() -> None:
    candidate, interview = _scheduled_candidate()
    _submit(
        candidate,
        interview,
        user=INTERVIEWER_USER_1,
        employee=INTERVIEWER_1,
        recommendation=Recommendation.HIRE,
    )
    _submit(
        candidate,
        interview,
        user=INTERVIEWER_USER_2,
        employee=INTERVIEWER_2,
        recommendation=Recommendation.NO_HIRE,
    )

    summary = interview_summary(candidate, interview.id)
    assert summary.both_submitted is True
    assert summary.dissent_detected is True
    assert len(summary.recommendations) == 2
    assert candidate.status is CandidateStatus.DECISION
    assert len(candidate.visible_scorecards(interview.id, viewer_user_id=uuid4())) == 2


def test_scorecard_without_dissent_is_not_flagged() -> None:
    candidate, interview = _scheduled_candidate()
    _submit(
        candidate,
        interview,
        user=INTERVIEWER_USER_1,
        employee=INTERVIEWER_1,
        recommendation=Recommendation.STRONG_HIRE,
    )
    _submit(
        candidate,
        interview,
        user=INTERVIEWER_USER_2,
        employee=INTERVIEWER_2,
        recommendation=Recommendation.HIRE,
    )

    assert interview_summary(candidate, interview.id).dissent_detected is False


def test_unassigned_interviewer_cannot_submit() -> None:
    candidate, interview = _scheduled_candidate()

    with pytest.raises(InvariantViolation, match="scorecard.interviewer.not_assigned"):
        _submit(
            candidate,
            interview,
            user=uuid4(),
            employee=uuid4(),
            recommendation=Recommendation.HIRE,
        )


def test_one_scorecard_per_interviewer() -> None:
    candidate, interview = _scheduled_candidate()
    _submit(
        candidate,
        interview,
        user=INTERVIEWER_USER_1,
        employee=INTERVIEWER_1,
        recommendation=Recommendation.HIRE,
    )

    with pytest.raises(InvariantViolation, match="scorecard.already_submitted"):
        _submit(
            candidate,
            interview,
            user=INTERVIEWER_USER_1,
            employee=INTERVIEWER_1,
            recommendation=Recommendation.NO_HIRE,
        )


def test_scorecard_is_immutable_after_submission() -> None:
    candidate, interview = _scheduled_candidate()
    scorecard = _submit(
        candidate,
        interview,
        user=INTERVIEWER_USER_1,
        employee=INTERVIEWER_1,
        recommendation=Recommendation.HIRE,
    )

    with pytest.raises(InvariantViolation, match="scorecard.locked"):
        scorecard.submit(
            recommendation=Recommendation.NO_HIRE,
            ratings={"tooling": 1},
            summary="Changed my mind",
            strengths=None,
            concerns=None,
            now=NOW,
        )


def test_scorecard_rejects_unknown_criterion() -> None:
    candidate, interview = _scheduled_candidate()

    with pytest.raises(InvariantViolation, match="scorecard.ratings.unknown_criterion"):
        candidate.submit_scorecard(
            scorecard_id=uuid4(),
            interview_id=interview.id,
            interviewer_user_id=INTERVIEWER_USER_1,
            interviewer_employee_id=INTERVIEWER_1,
            recommendation=Recommendation.HIRE,
            ratings={"charisma": 5},
            summary="x",
            now=NOW,
        )


def test_no_hire_scorecard_does_not_reject_the_candidate() -> None:
    candidate, interview = _scheduled_candidate()
    _submit(
        candidate,
        interview,
        user=INTERVIEWER_USER_1,
        employee=INTERVIEWER_1,
        recommendation=Recommendation.STRONG_NO_HIRE,
    )
    _submit(
        candidate,
        interview,
        user=INTERVIEWER_USER_2,
        employee=INTERVIEWER_2,
        recommendation=Recommendation.NO_HIRE,
    )

    assert candidate.status is CandidateStatus.DECISION
    assert candidate.rejected_at is None


def test_human_reject_requires_a_reason() -> None:
    candidate = _candidate()
    with pytest.raises(InvariantViolation, match="candidate.rejection_reason.invalid"):
        candidate.reject(reason="  ", now=NOW)

    candidate.reject(reason="Not enough dossier experience", now=NOW)
    assert candidate.status is CandidateStatus.REJECTED
    assert candidate.pull_events()[-1].event_type == "candidate.rejected"


def test_offer_cannot_be_made_before_both_scorecards() -> None:
    candidate, interview = _scheduled_candidate()
    _submit(
        candidate,
        interview,
        user=INTERVIEWER_USER_1,
        employee=INTERVIEWER_1,
        recommendation=Recommendation.HIRE,
    )

    with pytest.raises(InvalidTransition, match="candidate.offer.scorecards_incomplete"):
        candidate.make_offer(offer_id=uuid4(), offer_no="OF-2026-0001", now=NOW)


def test_offer_then_acceptance_then_hire_transitions() -> None:
    candidate, interview = _scheduled_candidate()
    _submit(
        candidate,
        interview,
        user=INTERVIEWER_USER_1,
        employee=INTERVIEWER_1,
        recommendation=Recommendation.HIRE,
    )
    _submit(
        candidate,
        interview,
        user=INTERVIEWER_USER_2,
        employee=INTERVIEWER_2,
        recommendation=Recommendation.HIRE,
    )
    offer_id = uuid4()

    candidate.make_offer(offer_id=offer_id, offer_no="OF-2026-0001", now=NOW)
    assert candidate.status is CandidateStatus.OFFER_SENT

    candidate.accept_offer(offer_id=offer_id, now=NOW)
    assert candidate.status is CandidateStatus.OFFER_ACCEPTED

    employee_id = uuid4()
    candidate.hire(
        employee_id=employee_id,
        contract_id=uuid4(),
        onboarding_task_ids=(uuid4(),),
        now=NOW,
    )
    assert candidate.status is CandidateStatus.HIRED
    assert candidate.pull_events()[-1].event_type == "candidate.hired"


def test_hire_requires_onboarding_tasks() -> None:
    candidate, interview = _scheduled_candidate()
    _submit(
        candidate,
        interview,
        user=INTERVIEWER_USER_1,
        employee=INTERVIEWER_1,
        recommendation=Recommendation.HIRE,
    )
    _submit(
        candidate,
        interview,
        user=INTERVIEWER_USER_2,
        employee=INTERVIEWER_2,
        recommendation=Recommendation.HIRE,
    )
    candidate.make_offer(offer_id=uuid4(), offer_no="OF-2026-0001", now=NOW)
    candidate.accept_offer(offer_id=uuid4(), now=NOW)

    with pytest.raises(InvariantViolation, match="candidate.hire.onboarding_required"):
        candidate.hire(employee_id=uuid4(), contract_id=uuid4(), onboarding_task_ids=(), now=NOW)


def test_scorecard_criteria_are_five_and_stable() -> None:
    assert len(SCORECARD_CRITERIA) == 5
    assert {criterion.key for criterion in SCORECARD_CRITERIA} == CRITERION_KEYS
    assert {"dossier_accuracy", "client_communication", "tooling", "autonomy"} <= CRITERION_KEYS


def test_content_hash_is_stable_for_the_same_content() -> None:
    first = scorecard_content_hash(
        interview_id=UUID("1a000000-0000-4000-8000-000000000001"),
        interviewer_user_id=INTERVIEWER_USER_1,
        recommendation="hire",
        ratings={"tooling": 3, "autonomy": 3},
        strengths=None,
        concerns=None,
        summary="Clear evidence.",
    )
    second = scorecard_content_hash(
        interview_id=UUID("1a000000-0000-4000-8000-000000000001"),
        interviewer_user_id=INTERVIEWER_USER_1,
        recommendation="hire",
        ratings={"autonomy": 3, "tooling": 3},
        strengths=None,
        concerns=None,
        summary="Clear evidence.",
    )

    assert first == second
    assert len(first) == 64


# --------------------------------------------------------------------------- offer


def _offer() -> Offer:
    return Offer.create(
        offer_id=uuid4(),
        organization_id=ORG,
        candidate_id=uuid4(),
        requisition_id=REQ,
        offer_no="OF-2026-0001",
        org_unit_id=UNIT,
        term_type=ContractTerm.FIXED_TERM,
        fte=Fte(Decimal("1")),
        salary=Money(amount=Decimal("15000")),
        start_date=date(2026, 2, 2),
        end_date=date(2026, 8, 2),
        probation_months=3,
        work_schedule_id=uuid4(),
        expires_at=NOW + timedelta(days=10),
        created_by_user_id=HR_USER,
        now=NOW,
    )


def test_offer_computes_probation_end() -> None:
    offer = _offer()

    assert offer.probation_end_date == date(2026, 5, 2)
    assert offer.status is OfferStatus.DRAFT
    assert offer.pull_events()[-1].event_type == "offer.created"


def test_offer_without_probation_has_no_end_date() -> None:
    offer = Offer.create(
        offer_id=uuid4(),
        organization_id=ORG,
        candidate_id=uuid4(),
        requisition_id=REQ,
        offer_no="OF-2026-0002",
        org_unit_id=UNIT,
        term_type=ContractTerm.INDEFINITE,
        fte=Fte(Decimal("1")),
        salary=Money(amount=Decimal("15000")),
        start_date=date(2026, 2, 2),
        probation_months=0,
        work_schedule_id=uuid4(),
        expires_at=NOW + timedelta(days=10),
        created_by_user_id=HR_USER,
        now=NOW,
    )

    assert offer.probation_end_date is None


def test_fixed_term_offer_requires_end_date() -> None:
    with pytest.raises(InvariantViolation, match="offer.fixed_term.end_date_required"):
        Offer.create(
            offer_id=uuid4(),
            organization_id=ORG,
            candidate_id=uuid4(),
            requisition_id=REQ,
            offer_no="OF-2026-0003",
            org_unit_id=UNIT,
            term_type=ContractTerm.FIXED_TERM,
            fte=Fte(Decimal("1")),
            salary=Money(amount=Decimal("15000")),
            start_date=date(2026, 2, 2),
            probation_months=0,
            work_schedule_id=uuid4(),
            expires_at=NOW + timedelta(days=10),
            created_by_user_id=HR_USER,
            now=NOW,
        )


def test_offer_send_then_accept() -> None:
    offer = _offer()
    token_hash = "a" * 64
    offer.send(token_hash=token_hash, now=NOW)

    assert offer.status is OfferStatus.SENT
    assert offer.acceptance_token_hash == token_hash
    assert offer.pull_events()[-1].event_type == "offer.sent"

    offer.accept(now=NOW + timedelta(days=1))
    assert offer.status is OfferStatus.ACCEPTED
    assert offer.responded_at == NOW + timedelta(days=1)
    assert offer.pull_events()[-1].event_type == "offer.accepted"


def test_offer_rejects_invalid_token_hash() -> None:
    offer = _offer()
    with pytest.raises(InvariantViolation, match="offer.token_hash.invalid"):
        offer.send(token_hash="not-a-hash", now=NOW)


def test_offer_expiry_blocks_acceptance_and_marks_expired() -> None:
    offer = _offer()
    offer.send(token_hash="b" * 64, now=NOW)

    assert offer.is_expired(now=NOW + timedelta(days=11)) is True
    with pytest.raises(InvalidTransition, match="offer.expired"):
        offer.accept(now=NOW + timedelta(days=11))

    offer.expire(now=NOW + timedelta(days=11))
    assert offer.status is OfferStatus.EXPIRED


def test_offer_decline() -> None:
    offer = _offer()
    offer.send(token_hash="c" * 64, now=NOW)
    offer.decline(now=NOW)
    assert offer.status is OfferStatus.DECLINED
    assert offer.responded_at == NOW


def test_offer_cannot_be_sent_twice() -> None:
    offer = _offer()
    offer.send(token_hash="d" * 64, now=NOW)
    with pytest.raises(InvalidTransition):
        offer.send(token_hash="e" * 64, now=NOW)


# --------------------------------------------------------------------------- onboarding


def test_onboarding_checklist_creates_pending_tasks() -> None:
    employee_id = uuid4()
    tasks = [
        OnboardingTask.create(
            task_id=uuid4(),
            organization_id=ORG,
            employee_id=employee_id,
            spec=spec,
            now=NOW,
        )
        for spec in ONBOARDING_CHECKLIST
    ]

    assert len(tasks) == 3
    assert all(task.status is LifecycleTaskStatus.PENDING for task in tasks)
    assert [task.sequence for task in tasks] == [1, 2, 3]
    assert all(task.title.startswith("hiring.onboarding.task.") for task in tasks)
    assert all(task.task_type in {"onboarding", "document"} for task in tasks)
