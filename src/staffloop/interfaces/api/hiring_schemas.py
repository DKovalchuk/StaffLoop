"""Pydantic schemas for the T08 hiring surface (SPEC/04_API.yaml hiring components)."""

from __future__ import annotations

from datetime import date, datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

Locale = Literal["ru", "ro", "en"]
TermType = Literal["indefinite", "fixed_term"]
CandidateStatusType = Literal[
    "applied",
    "screening",
    "interview",
    "decision",
    "offer_sent",
    "offer_accepted",
    "hired",
    "rejected",
]
OfferStatusType = Literal["draft", "sent", "accepted", "declined", "expired"]
RecommendationType = Literal["strong_hire", "hire", "no_hire", "strong_no_hire"]
ScorecardStateType = Literal["open", "submitted_sealed", "both_submitted"]
LifecycleTaskStatusType = Literal["pending", "in_progress", "done", "blocked"]
DocumentFamilyType = Literal["offer", "cim", "ordin", "adeverinta"]
DocumentStatusType = Literal["draft", "generated", "voided"]


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class MoneyModel(_Model):
    amount: str = Field(pattern=r"^[0-9]+(\.[0-9]{1,2})?$")
    currency: Literal["MDL"] = "MDL"


class SalaryRangeModel(_Model):
    min: MoneyModel
    max: MoneyModel


class PageMetaModel(_Model):
    page: int = Field(ge=1)
    page_size: int = Field(ge=1)
    total: int = Field(ge=0)
    pages: int = Field(ge=0)


# --------------------------------------------------------------------------- requisitions


class RequisitionCreateRequest(_Model):
    title: str = Field(min_length=3, max_length=200)
    org_unit_id: UUID
    position_id: UUID
    headcount: int = Field(ge=1, le=10)
    term_type: TermType
    fte: float = Field(default=1.0, ge=0.1, le=1.5)
    salary_range: SalaryRangeModel | None = None
    target_start_date: date
    reason: str = Field(min_length=10, max_length=2000)
    hiring_manager_employee_id: UUID
    locale: Locale = "ru"


class RequisitionViewSchema(_Model):
    id: UUID
    title: str
    org_unit_id: UUID
    position_id: UUID | None
    headcount: int = Field(ge=1)
    term_type: TermType
    fte: float = Field(ge=0.1, le=1.5)
    salary_min: MoneyModel | None = None
    salary_max: MoneyModel | None = None
    filled_count: int = Field(ge=0)
    is_open: bool
    hiring_manager_employee_id: UUID
    created_at: datetime
    version: int = Field(ge=0)


class RequisitionListSchema(_Model):
    items: list[RequisitionViewSchema]
    meta: PageMetaModel


# --------------------------------------------------------------------------- candidates


class CitationModel(_Model):
    field: str
    quote: str = Field(max_length=500)
    page: int | None = Field(default=None, ge=1)
    confidence: float = Field(default=1, ge=0, le=1)


class CvProfileModel(_Model):
    summary: str = Field(default="", max_length=3000)
    skills: list[str] = Field(default_factory=list)
    experience: list[dict[str, Any]] = Field(default_factory=list)
    education: list[dict[str, Any]] = Field(default_factory=list)
    languages: list[str] = Field(default_factory=list)
    citations: list[CitationModel] = Field(default_factory=list)
    requires_human_review: Literal[True] = True


class CandidateCreateRequest(_Model):
    requisition_id: UUID
    first_name: str = Field(min_length=1, max_length=100)
    last_name: str = Field(min_length=1, max_length=100)
    email: str = Field(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    phone: str | None = Field(default=None, max_length=32)
    source: Literal["referral", "careers_page", "agency", "other"]
    cv_document_id: UUID | None = None
    locale: Locale = "ru"
    profile: CvProfileModel | None = None


class InterviewSlotModel(_Model):
    start_at: datetime
    end_at: datetime
    timezone: Literal["Europe/Chisinau"] = "Europe/Chisinau"


class ScorecardCriterionModel(_Model):
    key: str
    label_key: str
    max_score: Literal[5] = 5
    weight: float = 1


class InterviewContextModel(_Model):
    interview_id: UUID
    candidate_id: UUID
    requisition_id: UUID
    round: int = Field(ge=1)
    scheduled_at: datetime | None = None
    duration_minutes: int = Field(ge=15)
    mode: Literal["onsite", "video"]
    proposed_slots: list[InterviewSlotModel] = Field(min_length=3, max_length=3)
    scorecard_state: ScorecardStateType
    scorecards_submitted: int = Field(ge=0, le=3)
    blind: Literal[True] = True
    can_view_other_scorecard: Literal[False] = False
    my_scorecard: dict[str, Any]
    criteria: list[ScorecardCriterionModel] = Field(min_length=5, max_length=5)


class CandidateViewSchema(_Model):
    id: UUID
    requisition_id: UUID
    first_name: str
    last_name: str
    email: str
    phone: str | None = None
    status: CandidateStatusType
    profile: CvProfileModel | None = None
    interview_context: InterviewContextModel | None = None
    applied_at: datetime
    created_at: datetime
    version: int = Field(ge=0)


class CandidateListSchema(_Model):
    items: list[CandidateViewSchema]
    meta: PageMetaModel


class CvParseRequest(_Model):
    document_id: UUID | None = None
    advance_to_screening: bool = False
    force_llm: bool = False


class CvParseResponse(_Model):
    candidate_id: UUID
    profile: CvProfileModel
    degraded: bool
    requires_human_review: bool
    model: str | None = None
    status: CandidateStatusType | None = None


# --------------------------------------------------------------------------- interviews


class InterviewCreateRequest(_Model):
    candidate_id: UUID
    requisition_id: UUID
    round: int = Field(default=1, ge=1)
    interviewer_employee_ids: list[UUID] = Field(min_length=2, max_length=3)
    proposed_slots: list[InterviewSlotModel] = Field(min_length=3, max_length=3)
    selected_slot_index: int | None = Field(default=None, ge=0, le=2)
    duration_minutes: int = Field(default=60, ge=15, le=240)
    mode: Literal["onsite", "video"]
    location: str | None = Field(default=None, max_length=200)
    locale: Locale = "ru"


class InterviewViewSchema(_Model):
    id: UUID
    candidate_id: UUID
    requisition_id: UUID
    round: int = Field(ge=1)
    interviewer_employee_ids: list[UUID]
    proposed_slots: list[InterviewSlotModel] = Field(min_length=3, max_length=3)
    selected_slot_index: int = Field(ge=0, le=2)
    scheduled_at: datetime | None = None
    duration_minutes: int = Field(ge=15)
    mode: Literal["onsite", "video"]
    scorecards_submitted: int = Field(ge=0)
    blind: bool
    created_at: datetime


class ScorecardCreateRequest(_Model):
    interview_id: UUID
    candidate_id: UUID
    interviewer_user_id: UUID
    ratings: dict[str, Annotated[int, Field(ge=1, le=5)]] = Field(min_length=1, max_length=10)
    recommendation: RecommendationType
    strengths: str | None = Field(default=None, max_length=2000)
    concerns: str | None = Field(default=None, max_length=2000)
    summary: str = Field(min_length=1, max_length=4000)


class ScorecardViewSchema(_Model):
    id: UUID
    interview_id: UUID
    candidate_id: UUID
    interviewer_user_id: UUID
    interviewer_employee_id: UUID
    is_blind: bool
    recommendation: RecommendationType | None = None
    submitted_at: datetime | None = None
    locked: bool
    both_submitted: bool
    dissent_detected: bool = False


# --------------------------------------------------------------------------- offers


class OfferCreateRequest(_Model):
    candidate_id: UUID
    requisition_id: UUID
    position_id: UUID
    start_date: date
    salary: MoneyModel
    probation_months: int = Field(default=3, ge=0, le=6)
    work_schedule_id: UUID
    end_date: date | None = None
    expires_at: datetime
    locale: Locale = "ru"
    send: bool = True


class DocumentMetaModel(_Model):
    id: UUID
    family: DocumentFamilyType
    locale: Locale
    employee_id: UUID | None = None
    candidate_id: UUID | None = None
    status: DocumentStatusType
    generated_at: datetime
    order_type: str | None = None
    template_version: int | None = Field(default=None, ge=1)
    template_sha256: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")
    sha256: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")
    file_name: str | None = None


class OfferViewSchema(_Model):
    id: UUID
    offer_no: str
    candidate_id: UUID
    status: OfferStatusType
    start_date: date
    salary: MoneyModel
    probation_end_date: date | None = None
    expires_at: datetime
    document: DocumentMetaModel | None = None
    version: int = Field(ge=0)


class OfferCreateResponse(OfferViewSchema):
    """POST /hr/offers answer: the offer plus the one-time candidate acceptance link.

    The raw token is returned exactly once, by this create response only; no GET re-exposes
    it and only its SHA-256 is stored (SPEC/04 hr_offers_create, SPEC/16 §16.1).
    """

    accept_token: str | None = None
    accept_link: str | None = None


class OfferAcceptRequest(_Model):
    full_name: str = Field(min_length=2, max_length=200)
    consent: Literal[True]
    locale: Locale


class EmployeeSummaryModel(_Model):
    id: UUID
    status: Literal["active", "on_leave", "leaving", "terminated", "alumni"]
    org_unit_id: UUID
    position_id: UUID | None = None
    manager_employee_id: UUID | None = None
    fte: float = Field(ge=0, le=1.5)


class LifecycleTaskViewSchema(_Model):
    id: UUID
    task_type: str
    title: str
    description: str | None = None
    assigned_user_id: UUID | None = None
    status: LifecycleTaskStatusType
    due_at: datetime | None = None
    blocked_reason: str | None = None
    completed_at: datetime | None = None
    completed_by_user_id: UUID | None = None
    sequence: int = Field(ge=1)
    version: int = Field(ge=0)


class StateTransitionModel(_Model):
    from_: str = Field(alias="from")
    to: str
    trigger: str

    model_config = ConfigDict(extra="forbid", populate_by_name=True)


class OfferAcceptResponse(_Model):
    offer_id: UUID
    offer_status: OfferStatusType
    candidate_id: UUID
    candidate_status: CandidateStatusType
    employee: EmployeeSummaryModel
    contract_id: UUID
    onboarding_tasks: list[LifecycleTaskViewSchema]
    documents: list[DocumentMetaModel]
    accepted_at: datetime
    state_transition: StateTransitionModel | None = None
