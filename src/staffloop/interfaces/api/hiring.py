"""Hiring API: requisitions, candidates, CV parsing, interviews, scorecards and offers.

The routes only translate HTTP to use cases; all authorization, idempotency, audit and domain
rules live in the application/domain layers. Mutation responses replay the stored body so a
retry never duplicates the hire (SPEC/04 x-idempotency).
"""

from __future__ import annotations

from decimal import Decimal
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import JSONResponse

from staffloop.application.hiring.common import HiringMutation
from staffloop.application.hiring.offers import AcceptOffer, CreateOffer
from staffloop.application.hiring.pipeline import (
    CreateCandidate,
    CreateInterview,
    CreateRequisition,
    ListCandidates,
    ListRequisitions,
    ParseCv,
    SubmitScorecard,
)
from staffloop.application.hiring.views import offer_accept_link
from staffloop.application.ports.identity import RateLimited, UnitOfWorkFactory
from staffloop.domain.hiring.candidate import InterviewMode, ProposedSlot, Recommendation
from staffloop.domain.hiring.cv_profile import Citation, CvProfile
from staffloop.domain.people.contract import ContractTerm
from staffloop.infrastructure.availability.calendars import load_holiday_calendar
from staffloop.infrastructure.security.rate_limit import offer_accept_keys
from staffloop.interfaces.api.deps import (
    CsrfProtected,
    CurrentSession,
    IdempotencyKey,
    canonical_request_hash,
    client_ip,
    get_clock,
    get_uow_factory,
)
from staffloop.interfaces.api.hiring_schemas import (
    CandidateCreateRequest,
    CandidateListSchema,
    CandidateStatusType,
    CandidateViewSchema,
    CvParseRequest,
    CvParseResponse,
    InterviewCreateRequest,
    InterviewViewSchema,
    OfferAcceptRequest,
    OfferAcceptResponse,
    OfferCreateRequest,
    OfferCreateResponse,
    RequisitionCreateRequest,
    RequisitionListSchema,
    RequisitionViewSchema,
    ScorecardCreateRequest,
    ScorecardViewSchema,
)

router = APIRouter(prefix="/api/v1", tags=["hiring"])

PageParam = Annotated[int, Query(ge=1)]
PageSizeParam = Annotated[int, Query(ge=1, le=100)]

OFFER_ACCEPT_LIMIT = 10
OFFER_ACCEPT_WINDOW_SECONDS = 60


def _mutation_response(result: HiringMutation) -> JSONResponse:
    headers = {"Idempotency-Replayed": "true"} if result.replayed else None
    return JSONResponse(content=result.body, status_code=result.status_code, headers=headers)


def _cv_profile(model: Any) -> CvProfile | None:
    if model is None:
        return None
    return CvProfile(
        summary=model.summary,
        skills=tuple(model.skills),
        experience=tuple(dict(item) for item in model.experience),
        education=tuple(dict(item) for item in model.education),
        languages=tuple(model.languages),
        citations=tuple(
            Citation(
                field=item.field,
                quote=item.quote,
                page=item.page,
                confidence=Decimal(str(item.confidence)),
            )
            for item in model.citations
        ),
    )


def _slots(models: list[Any]) -> tuple[ProposedSlot, ...]:
    return tuple(
        ProposedSlot(start_at=item.start_at, end_at=item.end_at, timezone=item.timezone)
        for item in models
    )


def _term_type(value: str) -> ContractTerm:
    return ContractTerm(value)


@router.get("/hr/requisitions", response_model=RequisitionListSchema)
def hr_requisitions_list(
    request: Request,
    current: CurrentSession,
    clock: Annotated[Any, Depends(get_clock)],
    uow_factory: Annotated[UnitOfWorkFactory, Depends(get_uow_factory)],
    page: PageParam = 1,
    page_size: PageSizeParam = 20,
    org_unit_id: UUID | None = None,
    open_only: bool = False,
) -> dict[str, Any]:
    return ListRequisitions(uow_factory, clock=clock).execute(
        actor_user_id=current.profile.user_id,
        org_unit_id=org_unit_id,
        open_only=open_only,
        page=page,
        page_size=page_size,
        request_id=request.state.request_id,
    )


@router.post("/hr/requisitions", response_model=RequisitionViewSchema)
def hr_requisitions_create(
    payload: RequisitionCreateRequest,
    request: Request,
    current: CurrentSession,
    csrf: CsrfProtected,
    idempotency_key: IdempotencyKey,
    clock: Annotated[Any, Depends(get_clock)],
    uow_factory: Annotated[UnitOfWorkFactory, Depends(get_uow_factory)],
) -> JSONResponse:
    salary_min = (
        Decimal(payload.salary_range.min.amount) if payload.salary_range is not None else None
    )
    salary_max = (
        Decimal(payload.salary_range.max.amount) if payload.salary_range is not None else None
    )
    currency = payload.salary_range.min.currency if payload.salary_range is not None else "MDL"
    result = CreateRequisition(uow_factory, clock=clock).execute(
        actor_user_id=current.profile.user_id,
        title=payload.title,
        org_unit_id=payload.org_unit_id,
        position_id=payload.position_id,
        headcount=payload.headcount,
        term_type=_term_type(payload.term_type),
        fte=Decimal(str(payload.fte)),
        salary_min=salary_min,
        salary_max=salary_max,
        currency=currency,
        target_start_date=payload.target_start_date,
        reason=payload.reason,
        hiring_manager_employee_id=payload.hiring_manager_employee_id,
        idempotency_key=idempotency_key,
        request_hash=canonical_request_hash(
            "POST", request.url.path, payload.model_dump(mode="json")
        ),
        method="POST",
        path=request.url.path,
        request_id=request.state.request_id,
    )
    return _mutation_response(result)


@router.get("/hr/candidates", response_model=CandidateListSchema)
def hr_candidates_list(
    request: Request,
    current: CurrentSession,
    clock: Annotated[Any, Depends(get_clock)],
    uow_factory: Annotated[UnitOfWorkFactory, Depends(get_uow_factory)],
    page: PageParam = 1,
    page_size: PageSizeParam = 20,
    requisition_id: UUID | None = None,
    candidate_id: UUID | None = None,
    interview_id: UUID | None = None,
    assigned_to_me: bool = False,
    status: CandidateStatusType | None = None,
    q: str | None = Query(default=None, max_length=100),
) -> dict[str, Any]:
    return ListCandidates(uow_factory, clock=clock).execute(
        actor_user_id=current.profile.user_id,
        requisition_id=requisition_id,
        candidate_id=candidate_id,
        interview_id=interview_id,
        assigned_to_me=assigned_to_me,
        status=status,
        query=q,
        page=page,
        page_size=page_size,
        request_id=request.state.request_id,
    )


@router.post("/hr/candidates", response_model=CandidateViewSchema)
def hr_candidates_create(
    payload: CandidateCreateRequest,
    request: Request,
    current: CurrentSession,
    csrf: CsrfProtected,
    idempotency_key: IdempotencyKey,
    clock: Annotated[Any, Depends(get_clock)],
    uow_factory: Annotated[UnitOfWorkFactory, Depends(get_uow_factory)],
) -> JSONResponse:
    result = CreateCandidate(uow_factory, clock=clock).execute(
        actor_user_id=current.profile.user_id,
        requisition_id=payload.requisition_id,
        first_name=payload.first_name,
        last_name=payload.last_name,
        email=payload.email,
        phone=payload.phone,
        source=payload.source,
        locale=payload.locale,
        profile=_cv_profile(payload.profile),
        idempotency_key=idempotency_key,
        request_hash=canonical_request_hash(
            "POST", request.url.path, payload.model_dump(mode="json")
        ),
        method="POST",
        path=request.url.path,
        request_id=request.state.request_id,
    )
    return _mutation_response(result)


@router.post("/hr/candidates/{candidate_id}/parse-cv", response_model=CvParseResponse)
def hr_candidate_parse_cv(
    candidate_id: UUID,
    payload: CvParseRequest,
    request: Request,
    current: CurrentSession,
    csrf: CsrfProtected,
    idempotency_key: IdempotencyKey,
    clock: Annotated[Any, Depends(get_clock)],
    uow_factory: Annotated[UnitOfWorkFactory, Depends(get_uow_factory)],
) -> JSONResponse:
    result = ParseCv(uow_factory, clock=clock).execute(
        actor_user_id=current.profile.user_id,
        candidate_id=candidate_id,
        document_id=payload.document_id,
        advance_to_screening=payload.advance_to_screening,
        force_llm=payload.force_llm,
        offline=bool(request.app.state.settings.offline),
        idempotency_key=idempotency_key,
        request_hash=canonical_request_hash(
            "POST", request.url.path, payload.model_dump(mode="json")
        ),
        method="POST",
        path=request.url.path,
        request_id=request.state.request_id,
    )
    return _mutation_response(result)


@router.post("/hr/interviews", response_model=InterviewViewSchema)
def hr_interviews_create(
    payload: InterviewCreateRequest,
    request: Request,
    current: CurrentSession,
    csrf: CsrfProtected,
    idempotency_key: IdempotencyKey,
    clock: Annotated[Any, Depends(get_clock)],
    uow_factory: Annotated[UnitOfWorkFactory, Depends(get_uow_factory)],
) -> JSONResponse:
    result = CreateInterview(uow_factory, clock=clock, calendars=load_holiday_calendar).execute(
        actor_user_id=current.profile.user_id,
        candidate_id=payload.candidate_id,
        requisition_id=payload.requisition_id,
        round_no=payload.round,
        interviewer_employee_ids=tuple(payload.interviewer_employee_ids),
        proposed_slots=_slots(list(payload.proposed_slots)),
        selected_slot_index=payload.selected_slot_index,
        duration_minutes=payload.duration_minutes,
        mode=InterviewMode(payload.mode),
        idempotency_key=idempotency_key,
        request_hash=canonical_request_hash(
            "POST", request.url.path, payload.model_dump(mode="json")
        ),
        method="POST",
        path=request.url.path,
        request_id=request.state.request_id,
    )
    return _mutation_response(result)


@router.post("/hr/scorecards", response_model=ScorecardViewSchema)
def hr_scorecards_create(
    payload: ScorecardCreateRequest,
    request: Request,
    current: CurrentSession,
    csrf: CsrfProtected,
    idempotency_key: IdempotencyKey,
    clock: Annotated[Any, Depends(get_clock)],
    uow_factory: Annotated[UnitOfWorkFactory, Depends(get_uow_factory)],
) -> JSONResponse:
    result = SubmitScorecard(uow_factory, clock=clock).execute(
        actor_user_id=current.profile.user_id,
        interview_id=payload.interview_id,
        candidate_id=payload.candidate_id,
        interviewer_user_id=payload.interviewer_user_id,
        recommendation=Recommendation(payload.recommendation),
        ratings=dict(payload.ratings),
        summary=payload.summary,
        strengths=payload.strengths,
        concerns=payload.concerns,
        idempotency_key=idempotency_key,
        request_hash=canonical_request_hash(
            "POST", request.url.path, payload.model_dump(mode="json")
        ),
        method="POST",
        path=request.url.path,
        request_id=request.state.request_id,
    )
    return _mutation_response(result)


@router.post("/hr/offers", response_model=OfferCreateResponse)
def hr_offers_create(
    payload: OfferCreateRequest,
    request: Request,
    current: CurrentSession,
    csrf: CsrfProtected,
    idempotency_key: IdempotencyKey,
    clock: Annotated[Any, Depends(get_clock)],
    uow_factory: Annotated[UnitOfWorkFactory, Depends(get_uow_factory)],
) -> JSONResponse:
    result = CreateOffer(
        uow_factory,
        clock=clock,
        documents=getattr(request.app.state, "hiring_documents", None),
    ).execute(
        actor_user_id=current.profile.user_id,
        candidate_id=payload.candidate_id,
        requisition_id=payload.requisition_id,
        position_id=payload.position_id,
        start_date=payload.start_date,
        salary=Decimal(payload.salary.amount),
        currency=payload.salary.currency,
        probation_months=payload.probation_months,
        work_schedule_id=payload.work_schedule_id,
        end_date=payload.end_date,
        expires_at=payload.expires_at,
        send=payload.send,
        locale=payload.locale,
        idempotency_key=idempotency_key,
        request_hash=canonical_request_hash(
            "POST", request.url.path, payload.model_dump(mode="json")
        ),
        method="POST",
        path=request.url.path,
        request_id=request.state.request_id,
    )
    body = dict(result.body)
    document = body.get("document")
    document_id = document.get("id") if isinstance(document, dict) else None
    body["accept_token"] = result.token
    body["accept_link"] = (
        offer_accept_link(document_id, result.token)
        if result.token is not None and document_id is not None
        else None
    )
    headers = {"Idempotency-Replayed": "true"} if result.replayed else None
    return JSONResponse(content=body, status_code=result.status_code, headers=headers)


@router.post("/offers/{token}/accept", response_model=OfferAcceptResponse)
def offer_accept(
    token: str,
    payload: OfferAcceptRequest,
    request: Request,
    idempotency_key: IdempotencyKey,
    clock: Annotated[Any, Depends(get_clock)],
    uow_factory: Annotated[UnitOfWorkFactory, Depends(get_uow_factory)],
) -> JSONResponse:
    limiter = request.app.state.offer_accept_limiter
    now = clock.now()
    token_key, ip_key = offer_accept_keys(token, client_ip(request))
    for key in (token_key, ip_key):
        retry_after = limiter.retry_after(
            key=key,
            limit=OFFER_ACCEPT_LIMIT,
            window_seconds=OFFER_ACCEPT_WINDOW_SECONDS,
            now=now,
        )
        if retry_after is not None:
            raise RateLimited(retry_after)
    for key in (token_key, ip_key):
        limiter.record(key=key, now=now)

    result = AcceptOffer(
        uow_factory,
        clock=clock,
        documents=getattr(request.app.state, "hiring_documents", None),
    ).execute(
        token=token,
        full_name=payload.full_name,
        consent=bool(payload.consent),
        locale=payload.locale,
        idempotency_key=idempotency_key,
        request_hash=canonical_request_hash(
            "POST", request.url.path, payload.model_dump(mode="json")
        ),
        method="POST",
        path=request.url.path,
        request_id=request.state.request_id,
    )
    return _mutation_response(result)
