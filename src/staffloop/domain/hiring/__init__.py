"""Hiring bounded context: requisitions, candidates, interviews, scorecards and offers."""

from staffloop.domain.hiring.candidate import (
    Candidate,
    CandidateStatus,
    Interview,
    InterviewMode,
    InterviewSummary,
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
    OnboardingTaskSpec,
)
from staffloop.domain.hiring.requisition import Requisition
from staffloop.domain.hiring.scoring import (
    CRITERION_KEYS,
    SCORECARD_CRITERIA,
    ScorecardCriterion,
    criteria_payload,
    scorecard_content_hash,
)

__all__ = [
    "CRITERION_KEYS",
    "ONBOARDING_CHECKLIST",
    "SCORECARD_CRITERIA",
    "Candidate",
    "CandidateStatus",
    "Citation",
    "CvProfile",
    "Interview",
    "InterviewMode",
    "InterviewSummary",
    "LifecycleTaskStatus",
    "Offer",
    "OfferStatus",
    "OnboardingTask",
    "OnboardingTaskSpec",
    "ProposedSlot",
    "Recommendation",
    "Requisition",
    "Scorecard",
    "ScorecardCriterion",
    "ScorecardState",
    "criteria_payload",
    "interview_summary",
    "scorecard_content_hash",
]
