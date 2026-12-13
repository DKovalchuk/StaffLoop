"""Offboarding API: resignation, case list and checklist completion (SPEC/04, T09).

The routes translate HTTP to use cases; authorization, idempotency, audit and the date-X
system action live in the application/domain layers. The response bodies follow the SPEC/04
schemas so the T07 UI and T10 documents can consume them unchanged.
"""

from __future__ import annotations

from datetime import date
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, model_validator

from staffloop.application.offboarding import (
    CompleteOffboardingTask,
    ListOffboardingCases,
    SubmitResignation,
)
from staffloop.infrastructure.availability.calendars import load_holiday_calendar
from staffloop.interfaces.api.deps import (
    CsrfProtected,
    CurrentSession,
    IdempotencyKey,
    canonical_request_hash,
    get_clock,
    get_uow_factory,
)

router = APIRouter(prefix="/api/v1", tags=["offboarding"])

PageParam = Annotated[int, Query(ge=1)]
PageSizeParam = Annotated[int, Query(ge=1, le=100)]


class ResignationCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    resignation_date: date
    ground: Literal["standard", "art_85_2"] = "standard"
    reason: str | None = Field(default=None, max_length=1000)
    requested_last_working_day: date | None = None
    handover_note: str | None = Field(default=None, max_length=2000)
    locale: Literal["ru", "ro", "en"] | None = None

    @model_validator(mode="after")
    def _dates_ordered(self) -> ResignationCreateRequest:
        if (
            self.requested_last_working_day is not None
            and self.requested_last_working_day < self.resignation_date
        ):
            raise ValueError("requested_last_working_day must not be before resignation_date")
        return self


class TaskEvidence(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal["note", "document", "signature"]
    document_id: UUID | None = None
    note: str | None = Field(default=None, max_length=2000)

    @model_validator(mode="after")
    def _evidence_shape(self) -> TaskEvidence:
        if self.kind == "note" and not (self.note or "").strip():
            raise ValueError("note is required when evidence.kind=note")
        if self.kind == "document" and self.document_id is None:
            raise ValueError("document_id is required when evidence.kind=document")
        return self


class TaskCompleteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    evidence: TaskEvidence
    expected_version: int = Field(ge=0)


def _mutation_response(result: Any, *, status_code: int | None = None) -> JSONResponse:
    return JSONResponse(
        content=result.body,
        status_code=status_code or result.status_code,
        headers={"Idempotency-Replayed": "true"} if result.replayed else None,
    )


@router.post("/me/resignation")
def me_resignation_create(
    payload: ResignationCreateRequest,
    request: Request,
    current: CurrentSession,
    csrf: CsrfProtected,
    idempotency_key: IdempotencyKey,
    clock: Annotated[Any, Depends(get_clock)],
    uow_factory: Annotated[Any, Depends(get_uow_factory)],
) -> JSONResponse:
    calendars = {
        payload.resignation_date.year: load_holiday_calendar(payload.resignation_date.year)
    }
    result = SubmitResignation(uow_factory, clock=clock).execute(
        actor_user_id=current.profile.user_id,
        resignation_date=payload.resignation_date,
        ground=payload.ground,
        reason=payload.reason,
        requested_last_working_day=payload.requested_last_working_day,
        handover_note=payload.handover_note,
        locale=payload.locale,
        calendars=calendars,
        idempotency_key=idempotency_key,
        request_hash=canonical_request_hash(
            "POST", request.url.path, payload.model_dump(mode="json")
        ),
        method="POST",
        path=request.url.path,
        request_id=request.state.request_id,
    )
    return _mutation_response(result, status_code=201)


@router.get("/hr/offboarding")
def hr_offboarding_list(
    request: Request,
    current: CurrentSession,
    clock: Annotated[Any, Depends(get_clock)],
    uow_factory: Annotated[Any, Depends(get_uow_factory)],
    status: Literal[
        "initiated",
        "notice_running",
        "handover",
        "settled",
        "terminated",
        "archived",
        "cancelled",
    ]
    | None = None,
    employee_id: UUID | None = None,
    page: PageParam = 1,
    page_size: PageSizeParam = 20,
) -> dict[str, object]:
    return ListOffboardingCases(uow_factory, clock=clock).execute(
        actor_user_id=current.profile.user_id,
        status=status,
        employee_id=employee_id,
        page=page,
        page_size=page_size,
        request_id=request.state.request_id,
    )


@router.post("/hr/offboarding/{case_id}/tasks/{task_id}/complete")
def hr_offboarding_task_complete(
    case_id: UUID,
    task_id: UUID,
    payload: TaskCompleteRequest,
    request: Request,
    current: CurrentSession,
    csrf: CsrfProtected,
    idempotency_key: IdempotencyKey,
    clock: Annotated[Any, Depends(get_clock)],
    uow_factory: Annotated[Any, Depends(get_uow_factory)],
) -> JSONResponse:
    result = CompleteOffboardingTask(uow_factory, clock=clock).execute(
        actor_user_id=current.profile.user_id,
        case_id=case_id,
        task_id=task_id,
        evidence_kind=payload.evidence.kind,
        evidence_note=payload.evidence.note,
        evidence_document_id=payload.evidence.document_id,
        expected_version=payload.expected_version,
        idempotency_key=idempotency_key,
        request_hash=canonical_request_hash(
            "POST", request.url.path, payload.model_dump(mode="json")
        ),
        method="POST",
        path=request.url.path,
        request_id=request.state.request_id,
    )
    return _mutation_response(result)
