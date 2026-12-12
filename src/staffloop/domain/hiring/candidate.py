"""Candidate aggregate: pipeline, interviews, blind scorecards and offer hand-off.

One Candidate aggregate root owns its interviews and scorecards, so the blind-scorecard rule
and the one-scorecard-per-interviewer rule are enforced inside a single consistency boundary
(SPEC/02, SPEC/13 §7). Events are recorded on the aggregate root; the application layer
writes them to the event store and audit trail in the same transaction.

The pipeline never rejects a candidate on its own: the only rejection factory is an explicit
human ``reject()`` command, and no scorecard outcome can call it.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Any
from uuid import UUID

from staffloop.domain.hiring.cv_profile import CvProfile
from staffloop.domain.hiring.events import json_safe
from staffloop.domain.hiring.scoring import CRITERION_KEYS, scorecard_content_hash
from staffloop.domain.shared.entity import AggregateRoot
from staffloop.domain.shared.errors import InvalidTransition, InvariantViolation
from staffloop.domain.shared.events import DomainEvent
from staffloop.domain.shared.ids import new_id

_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_BUSINESS_TIMEZONE = "Europe/Chisinau"


class CandidateStatus(StrEnum):
    APPLIED = "applied"
    SCREENING = "screening"
    INTERVIEW = "interview"
    DECISION = "decision"
    OFFER_SENT = "offer_sent"
    OFFER_ACCEPTED = "offer_accepted"
    HIRED = "hired"
    REJECTED = "rejected"


class Recommendation(StrEnum):
    STRONG_HIRE = "strong_hire"
    HIRE = "hire"
    NO_HIRE = "no_hire"
    STRONG_NO_HIRE = "strong_no_hire"

    @property
    def positive(self) -> bool:
        return self in {Recommendation.STRONG_HIRE, Recommendation.HIRE}


class InterviewMode(StrEnum):
    ONSITE = "onsite"
    VIDEO = "video"
    PHONE = "phone"


class ScorecardState(StrEnum):
    OPEN = "open"
    SUBMITTED_SEALED = "submitted_sealed"
    BOTH_SUBMITTED = "both_submitted"


@dataclass(frozen=True, slots=True, kw_only=True)
class ProposedSlot:
    """One ranked interview slot; stored as JSON in ``interviews.proposed_slots``."""

    start_at: datetime
    end_at: datetime
    timezone: str = _BUSINESS_TIMEZONE

    def __post_init__(self) -> None:
        if self.start_at.tzinfo is None or self.end_at.tzinfo is None:
            raise InvariantViolation("interview.slot.naive")
        if self.end_at <= self.start_at:
            raise InvariantViolation("interview.slot.range.invalid")
        if self.timezone != _BUSINESS_TIMEZONE:
            raise InvariantViolation("interview.slot.timezone.invalid")

    def to_payload(self) -> dict[str, str]:
        return {
            "start_at": self.start_at.isoformat(),
            "end_at": self.end_at.isoformat(),
            "timezone": self.timezone,
        }


def datum(value: object) -> datetime:
    if isinstance(value, datetime):
        parsed = value
    elif isinstance(value, str):
        parsed = datetime.fromisoformat(value)
    else:
        raise InvariantViolation("interview.slot.instant.invalid")
    if parsed.tzinfo is None:
        raise InvariantViolation("interview.slot.naive")
    return parsed


@dataclass(eq=False, kw_only=True)
class Interview:
    """Interview entity inside the Candidate aggregate."""

    id: UUID
    organization_id: UUID
    candidate_id: UUID
    requisition_id: UUID
    round: int
    duration_minutes: int
    mode: InterviewMode
    interviewer_employee_ids: tuple[UUID, ...]
    proposed_slots: tuple[ProposedSlot, ...]
    scheduled_at: datetime | None = None
    completed_at: datetime | None = None
    cancelled_at: datetime | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None
    version: int = 0

    def __post_init__(self) -> None:
        if self.round < 1:
            raise InvariantViolation("interview.round.invalid")
        if not 15 <= self.duration_minutes <= 240:
            raise InvariantViolation("interview.duration.invalid")
        if not isinstance(self.mode, InterviewMode):
            raise InvariantViolation("interview.mode.invalid")
        if not self.interviewer_employee_ids:
            raise InvariantViolation("interview.interviewers.required")
        if len(set(self.interviewer_employee_ids)) != len(self.interviewer_employee_ids):
            raise InvariantViolation("interview.interviewers.duplicate")
        if len(self.interviewer_employee_ids) > 5:
            raise InvariantViolation("interview.interviewers.too_many")
        if len(self.proposed_slots) != 3:
            raise InvariantViolation("interview.slots.three_required")
        if self.completed_at is not None and self.cancelled_at is not None:
            raise InvariantViolation("interview.outcome.exclusive")
        if self.scheduled_at is not None and self.scheduled_at.tzinfo is None:
            raise InvariantViolation("interview.scheduled_at.naive")

    @property
    def selected_slot_index(self) -> int:
        if self.scheduled_at is None:
            return 0
        for index, slot in enumerate(self.proposed_slots):
            if slot.start_at == self.scheduled_at:
                return index
        return 0

    def slot_for(self, index: int) -> ProposedSlot:
        if not 0 <= index < len(self.proposed_slots):
            raise InvariantViolation("interview.slot.index.invalid")
        return self.proposed_slots[index]


@dataclass(eq=False, kw_only=True)
class Scorecard:
    """Blind scorecard entity; immutable once submitted."""

    id: UUID
    organization_id: UUID
    interview_id: UUID
    interviewer_user_id: UUID
    interviewer_employee_id: UUID
    is_blind: bool = True
    recommendation: Recommendation | None = None
    ratings: dict[str, int] | None = None
    strengths: str | None = None
    concerns: str | None = None
    summary: str | None = None
    content_hash: str | None = None
    submitted_at: datetime | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None
    version: int = 0

    def __post_init__(self) -> None:
        if not self.is_blind:
            raise InvariantViolation("scorecard.blind.required")
        submitted_fields = (self.recommendation, self.ratings, self.summary)
        if self.submitted_at is None and any(item is not None for item in submitted_fields):
            raise InvariantViolation("scorecard.content.before_submit")
        if self.submitted_at is not None and not all(item is not None for item in submitted_fields):
            raise InvariantViolation("scorecard.content.required")

    @property
    def submitted(self) -> bool:
        return self.submitted_at is not None

    def submit(
        self,
        *,
        recommendation: Recommendation,
        ratings: dict[str, int],
        summary: str,
        strengths: str | None,
        concerns: str | None,
        now: datetime,
    ) -> None:
        if self.submitted:
            raise InvariantViolation("scorecard.locked", details={"scorecard_id": str(self.id)})
        if not isinstance(recommendation, Recommendation):
            raise InvariantViolation("scorecard.recommendation.invalid")
        if not ratings or len(ratings) > 10:
            raise InvariantViolation("scorecard.ratings.invalid")
        for key, value in ratings.items():
            if key not in CRITERION_KEYS:
                raise InvariantViolation(
                    "scorecard.ratings.unknown_criterion", details={"key": key}
                )
            if not isinstance(value, int) or not 1 <= value <= 5:
                raise InvariantViolation("scorecard.ratings.invalid", details={"key": key})
        if not summary.strip():
            raise InvariantViolation("scorecard.summary.required")
        if len(summary) > 4000:
            raise InvariantViolation("scorecard.summary.too_long")
        for label, text in (("strengths", strengths), ("concerns", concerns)):
            if text is not None and len(text) > 2000:
                raise InvariantViolation(f"scorecard.{label}.too_long")

        self.recommendation = recommendation
        self.ratings = dict(sorted(ratings.items()))
        self.strengths = strengths
        self.concerns = concerns
        self.summary = summary
        self.content_hash = scorecard_content_hash(
            interview_id=self.interview_id,
            interviewer_user_id=self.interviewer_user_id,
            recommendation=recommendation.value,
            ratings=self.ratings,
            strengths=strengths,
            concerns=concerns,
            summary=summary,
        )
        self.submitted_at = now
        self.updated_at = now
        self.version += 1


@dataclass(frozen=True, slots=True)
class InterviewSummary:
    """Dissent evidence; recommendations stay hidden until every interviewer submitted."""

    interview_id: UUID
    state: ScorecardState
    scorecards_submitted: int
    recommendations: tuple[tuple[UUID, Recommendation], ...]
    dissent_detected: bool
    both_submitted: bool


def interview_summary(candidate: Candidate, interview_id: UUID) -> InterviewSummary:
    """Summary of one interview, blind until all assigned interviewers submitted."""
    interview = candidate.interview(interview_id)
    submitted = [
        scorecard
        for scorecard in candidate.scorecards
        if scorecard.interview_id == interview_id and scorecard.submitted
    ]
    both = len(submitted) == len(interview.interviewer_employee_ids)
    recommendations = (
        tuple(
            (scorecard.interviewer_user_id, scorecard.recommendation)
            for scorecard in submitted
            if scorecard.recommendation is not None
        )
        if both
        else ()
    )
    positives = {item.positive for _, item in recommendations}
    return InterviewSummary(
        interview_id=interview_id,
        state=(
            ScorecardState.BOTH_SUBMITTED
            if both
            else (ScorecardState.SUBMITTED_SEALED if submitted else ScorecardState.OPEN)
        ),
        scorecards_submitted=len(submitted),
        recommendations=recommendations,
        dissent_detected=len(positives) > 1,
        both_submitted=both,
    )


@dataclass(eq=False, kw_only=True)
class Candidate(AggregateRoot[UUID]):
    """Candidate pipeline aggregate root."""

    organization_id: UUID
    requisition_id: UUID
    first_name: str
    last_name: str
    email: str
    source: str
    status: CandidateStatus
    applied_at: datetime
    created_at: datetime
    updated_at: datetime
    person_id: UUID | None = None
    phone: str | None = None
    cv_profile: CvProfile | None = None
    rejected_at: datetime | None = None
    rejection_reason: str | None = None
    interviews: tuple[Interview, ...] = ()
    scorecards: tuple[Scorecard, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.status, CandidateStatus):
            raise InvariantViolation("candidate.status.invalid")
        if not self.first_name.strip() or not self.last_name.strip():
            raise InvariantViolation("candidate.name.required")
        if len(self.first_name) > 100 or len(self.last_name) > 100:
            raise InvariantViolation("candidate.name.too_long")
        if not _EMAIL.match(self.email):
            raise InvariantViolation("candidate.email.invalid")
        if self.applied_at.tzinfo is None or self.created_at.tzinfo is None:
            raise InvariantViolation("candidate.applied_at.naive")
        if self.status is CandidateStatus.REJECTED and self.rejected_at is None:
            raise InvariantViolation("candidate.rejected_at.required")
        if self.status is not CandidateStatus.REJECTED and self.rejected_at is not None:
            raise InvariantViolation("candidate.rejected_at.unexpected")
        interview_ids = {interview.id for interview in self.interviews}
        if len(interview_ids) != len(self.interviews):
            raise InvariantViolation("candidate.interviews.duplicate")
        seen_scorecards: set[tuple[UUID, UUID]] = set()
        for scorecard in self.scorecards:
            if scorecard.interview_id not in interview_ids:
                raise InvariantViolation("candidate.scorecard.interview_unknown")
            key = (scorecard.interview_id, scorecard.interviewer_user_id)
            if key in seen_scorecards:
                raise InvariantViolation("candidate.scorecard.duplicate")
            seen_scorecards.add(key)
            interview = next(item for item in self.interviews if item.id == scorecard.interview_id)
            if scorecard.interviewer_employee_id not in interview.interviewer_employee_ids:
                raise InvariantViolation("candidate.scorecard.not_assigned")

    # ------------------------------------------------------------------ factories
    @classmethod
    def apply(
        cls,
        *,
        candidate_id: UUID,
        organization_id: UUID,
        requisition_id: UUID,
        first_name: str,
        last_name: str,
        email: str,
        source: str,
        applied_at: datetime,
        profile: CvProfile | None = None,
        person_id: UUID | None = None,
        phone: str | None = None,
    ) -> Candidate:
        candidate = cls(
            id=candidate_id,
            organization_id=organization_id,
            requisition_id=requisition_id,
            first_name=first_name,
            last_name=last_name,
            email=email,
            source=source,
            status=CandidateStatus.SCREENING if profile is not None else CandidateStatus.APPLIED,
            applied_at=applied_at,
            created_at=applied_at,
            updated_at=applied_at,
            person_id=person_id,
            phone=phone,
            cv_profile=profile,
        )
        candidate._record(
            "candidate.applied",
            applied_at,
            requisition_id=requisition_id,
            has_profile=bool(profile),
        )
        if profile is not None:
            candidate._record("candidate.screened", applied_at, has_profile=True)
        return candidate

    # ------------------------------------------------------------------ commands
    def attach_profile(self, profile: CvProfile, *, now: datetime, advance: bool) -> None:
        if self.status not in {CandidateStatus.APPLIED, CandidateStatus.SCREENING}:
            raise InvalidTransition("candidate.profile.attach", details={"status": self.status})
        self.cv_profile = profile
        if advance and self.status is CandidateStatus.APPLIED:
            self.status = CandidateStatus.SCREENING
            self._record("candidate.screened", now, has_profile=True)
        else:
            self._touch()
            self.updated_at = now

    def schedule_interview(self, interview: Interview, *, now: datetime) -> None:
        self._require({CandidateStatus.SCREENING}, "candidate.interview.schedule")
        if interview.candidate_id != self.id:
            raise InvariantViolation("candidate.interview.foreign_candidate")
        if any(item.round == interview.round for item in self.interviews):
            raise InvariantViolation(
                "interview.round.duplicate", details={"round": interview.round}
            )
        interview.created_at = now
        interview.updated_at = now
        self.interviews = (*self.interviews, interview)
        self.status = CandidateStatus.INTERVIEW
        self.updated_at = now
        self._record(
            "candidate.interview_scheduled",
            now,
            interview_id=interview.id,
            round=interview.round,
            scheduled_at=(
                interview.scheduled_at.isoformat() if interview.scheduled_at is not None else None
            ),
        )
        self._record(
            "interview.scheduled",
            now,
            candidate_id=self.id,
            interview_id=interview.id,
            interviewer_employee_ids=[str(item) for item in interview.interviewer_employee_ids],
        )

    def submit_scorecard(
        self,
        *,
        scorecard_id: UUID,
        interview_id: UUID,
        interviewer_user_id: UUID,
        interviewer_employee_id: UUID,
        recommendation: Recommendation,
        ratings: dict[str, int],
        summary: str,
        now: datetime,
        strengths: str | None = None,
        concerns: str | None = None,
    ) -> Scorecard:
        self._require({CandidateStatus.INTERVIEW}, "candidate.scorecard.submit")
        interview = self.interview(interview_id)
        if interview.completed_at is not None or interview.cancelled_at is not None:
            raise InvalidTransition("candidate.interview.closed")
        if interviewer_employee_id not in interview.interviewer_employee_ids:
            raise InvariantViolation("scorecard.interviewer.not_assigned")
        existing = next(
            (
                card
                for card in self.scorecards
                if card.interview_id == interview_id
                and card.interviewer_user_id == interviewer_user_id
            ),
            None,
        )
        if existing is not None and existing.submitted:
            raise InvariantViolation("scorecard.already_submitted")
        if existing is not None:
            # The seed (and a future "save draft" flow) may pre-create an empty scorecard row;
            # submitting it keeps one scorecard per interviewer and immutability after submit.
            scorecard = existing
            scorecard.interviewer_employee_id = interviewer_employee_id
        else:
            scorecard = Scorecard(
                id=scorecard_id,
                organization_id=self.organization_id,
                interview_id=interview_id,
                interviewer_user_id=interviewer_user_id,
                interviewer_employee_id=interviewer_employee_id,
                is_blind=True,
            )
        scorecard.submit(
            recommendation=recommendation,
            ratings=ratings,
            summary=summary,
            strengths=strengths,
            concerns=concerns,
            now=now,
        )
        scorecard.created_at = scorecard.created_at or now
        scorecard.updated_at = now
        if existing is None:
            self.scorecards = (*self.scorecards, scorecard)
        self.updated_at = now
        self._touch()
        self._record(
            "scorecard.submitted",
            now,
            scorecard_id=scorecard_id,
            interview_id=interview_id,
            interviewer_user_id=interviewer_user_id,
            content_hash=scorecard.content_hash,
        )
        if self._all_submitted(interview):
            self.status = CandidateStatus.DECISION
            self._record(
                "scorecard.revealed",
                now,
                interview_id=interview_id,
                scorecards_submitted=len(self._submitted_for(interview_id)),
            )
        return scorecard

    def close_interviews(self, interview_id: UUID, *, now: datetime) -> None:
        """Human command: close interviews when both scorecards are in (guard)."""
        self._require({CandidateStatus.INTERVIEW}, "candidate.interviews.close")
        interview = self.interview(interview_id)
        if not self._all_submitted(interview):
            raise InvalidTransition("candidate.interviews.incomplete")
        self.status = CandidateStatus.DECISION
        self.updated_at = now
        self._touch()

    def make_offer(self, *, offer_id: UUID, offer_no: str, now: datetime) -> None:
        if self.status is CandidateStatus.INTERVIEW:
            open_interviews = [
                item
                for item in self.interviews
                if item.completed_at is None and item.cancelled_at is None
            ]
            if open_interviews and not all(self._all_submitted(item) for item in open_interviews):
                raise InvalidTransition("candidate.offer.scorecards_incomplete")
            self.status = CandidateStatus.DECISION
        self._require({CandidateStatus.DECISION}, "candidate.offer.make")
        self.status = CandidateStatus.OFFER_SENT
        self.updated_at = now
        self._record("candidate.offer_sent", now, offer_id=offer_id, offer_no=offer_no)

    def accept_offer(self, *, offer_id: UUID, now: datetime) -> None:
        self._require({CandidateStatus.OFFER_SENT}, "candidate.offer.accept")
        self.status = CandidateStatus.OFFER_ACCEPTED
        self.updated_at = now
        self._record("candidate.offer_accepted", now, offer_id=offer_id)

    def hire(
        self,
        *,
        employee_id: UUID,
        contract_id: UUID,
        onboarding_task_ids: tuple[UUID, ...],
        now: datetime,
    ) -> None:
        self._require({CandidateStatus.OFFER_ACCEPTED}, "candidate.hire")
        if not onboarding_task_ids:
            raise InvariantViolation("candidate.hire.onboarding_required")
        self.status = CandidateStatus.HIRED
        self.updated_at = now
        self._record(
            "candidate.hired",
            now,
            employee_id=employee_id,
            contract_id=contract_id,
            onboarding_task_ids=[str(item) for item in onboarding_task_ids],
        )

    def reject(self, *, reason: str, now: datetime) -> None:
        """Explicit human rejection. No pipeline step calls this command."""
        self._require(
            {
                CandidateStatus.APPLIED,
                CandidateStatus.SCREENING,
                CandidateStatus.INTERVIEW,
                CandidateStatus.DECISION,
            },
            "candidate.reject",
        )
        if not reason.strip() or len(reason) > 2000:
            raise InvariantViolation("candidate.rejection_reason.invalid")
        self.status = CandidateStatus.REJECTED
        self.rejected_at = now
        self.rejection_reason = reason
        self.updated_at = now
        self._record("candidate.rejected", now, reason=reason)

    # ------------------------------------------------------------------ queries
    def interview(self, interview_id: UUID) -> Interview:
        for interview in self.interviews:
            if interview.id == interview_id:
                return interview
        raise InvariantViolation("candidate.interview.unknown")

    def _submitted_for(self, interview_id: UUID) -> tuple[Scorecard, ...]:
        return tuple(
            card for card in self.scorecards if card.interview_id == interview_id and card.submitted
        )

    def _all_submitted(self, interview: Interview) -> bool:
        return len(self._submitted_for(interview.id)) == len(interview.interviewer_employee_ids)

    def visible_scorecards(
        self, interview_id: UUID, *, viewer_user_id: UUID
    ) -> tuple[Scorecard, ...]:
        """Own scorecard until every assigned interviewer submitted, then all.

        The other interviewer's raw scorecard is never returned before both are in; this is
        the blindness rule enforced server-side, not in the template (SPEC/13 §7).
        """
        interview = self.interview(interview_id)
        if self._all_submitted(interview):
            return self._submitted_for(interview_id)
        return tuple(
            card
            for card in self._submitted_for(interview_id)
            if card.interviewer_user_id == viewer_user_id
        )

    def scorecard_state(self, interview_id: UUID) -> ScorecardState:
        interview = self.interview(interview_id)
        submitted = self._submitted_for(interview_id)
        if self._all_submitted(interview):
            return ScorecardState.BOTH_SUBMITTED
        if submitted:
            return ScorecardState.SUBMITTED_SEALED
        return ScorecardState.OPEN

    # ------------------------------------------------------------------ internals
    def _require(self, allowed: set[CandidateStatus], code: str) -> None:
        if self.status not in allowed:
            raise InvalidTransition(code, details={"status": self.status.value})

    def _touch(self) -> None:
        self.version += 1

    def _record(self, event_type: str, now: datetime, **payload: Any) -> None:
        self._touch()
        self.record(
            DomainEvent(
                event_id=new_id(),
                event_type=event_type,
                event_version=1,
                occurred_at=now,
                aggregate_type="candidate",
                aggregate_id=self.id,
                aggregate_version=self.version,
                actor_type="system",
                payload=json_safe(dict(payload)),
            )
        )

    @classmethod
    def reconstitute(cls, **values: Any) -> Candidate:
        """Rebuild from persistence without emitting events."""
        return cls(**values)
