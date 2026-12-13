"""Unit tests for the P08b candidate board view (T17 slice B1)."""

from __future__ import annotations

from datetime import datetime, timedelta
from uuid import UUID
from zoneinfo import ZoneInfo

import pytest

from staffloop.application.hiring.views import candidate_board_view
from staffloop.domain.hiring.candidate import (
    Candidate,
    CandidateStatus,
    Interview,
    InterviewMode,
    ProposedSlot,
    Recommendation,
    Scorecard,
)
from staffloop.domain.hiring.scoring import CRITERION_KEYS

pytestmark = pytest.mark.unit

LOCAL = ZoneInfo("Europe/Chisinau")
NOW = datetime(2026, 6, 15, 9, 0, tzinfo=LOCAL)
ORG = UUID("01000000-0000-4000-8000-000000000001")
CANDIDATE = UUID("19000000-0000-4000-8000-000000000001")
REQUISITION = UUID("18000000-0000-4000-8000-000000000001")
INTERVIEW = UUID("1a000000-0000-4000-8000-000000000001")
INTERVIEWER_ONE = UUID("06000000-0000-4000-8000-000000000004")
INTERVIEWER_TWO = UUID("06000000-0000-4000-8000-000000000005")
USER_ONE = UUID("05000000-0000-4000-8000-000000000004")


def _candidate(
    *, interviews: tuple[Interview, ...] = (), scorecards: tuple[Scorecard, ...] = ()
) -> Candidate:
    return Candidate.reconstitute(
        id=CANDIDATE,
        version=0,
        organization_id=ORG,
        requisition_id=REQUISITION,
        first_name="Alexandru",
        last_name="Ursu",
        email="alexandru.ursu@example.invalid",
        source="referral",
        status=CandidateStatus.INTERVIEW if interviews else CandidateStatus.APPLIED,
        applied_at=NOW,
        created_at=NOW,
        updated_at=NOW,
        interviews=interviews,
        scorecards=scorecards,
    )


def _interview() -> Interview:
    slots = tuple(
        ProposedSlot(
            start_at=NOW + timedelta(days=1, hours=index),
            end_at=NOW + timedelta(days=1, hours=index + 1),
        )
        for index in range(3)
    )
    return Interview(
        id=INTERVIEW,
        organization_id=ORG,
        candidate_id=CANDIDATE,
        requisition_id=REQUISITION,
        round=1,
        duration_minutes=60,
        mode=InterviewMode.VIDEO,
        interviewer_employee_ids=(INTERVIEWER_ONE, INTERVIEWER_TWO),
        proposed_slots=slots,
        created_at=NOW,
        updated_at=NOW,
    )


def test_candidate_board_view_counts_only_submitted_scorecards() -> None:
    interview = _interview()
    submitted = Scorecard(
        id=UUID("1b000000-0000-4000-8000-000000000001"),
        organization_id=ORG,
        interview_id=INTERVIEW,
        interviewer_user_id=USER_ONE,
        interviewer_employee_id=INTERVIEWER_ONE,
        recommendation=Recommendation.HIRE,
        ratings={key: 3 for key in CRITERION_KEYS},
        summary="Solid dossier experience",
        submitted_at=NOW,
        created_at=NOW,
        updated_at=NOW,
    )
    pending = Scorecard(
        id=UUID("1b000000-0000-4000-8000-000000000002"),
        organization_id=ORG,
        interview_id=INTERVIEW,
        interviewer_user_id=UUID("05000000-0000-4000-8000-000000000005"),
        interviewer_employee_id=INTERVIEWER_TWO,
        created_at=NOW,
        updated_at=NOW,
    )

    view = candidate_board_view(
        _candidate(interviews=(interview,), scorecards=(submitted, pending)),
        requisition_title="Document Specialist",
        requisition_open=True,
    )

    assert view["scorecards_done"] == 1
    assert view["scorecards_total"] == 2
    assert view["scorecard_state"] == "submitted_sealed"
    assert view["requisition_title"] == "Document Specialist"
    assert view["requisition_open"] is True


def test_candidate_board_view_has_no_scorecards_without_an_interview() -> None:
    view = candidate_board_view(
        _candidate(),
        requisition_title="Document Specialist",
        requisition_open=False,
    )

    assert view["scorecards_done"] == 0
    assert view["scorecards_total"] == 0
    assert view["scorecard_state"] == "open"
    assert view["requisition_open"] is False
