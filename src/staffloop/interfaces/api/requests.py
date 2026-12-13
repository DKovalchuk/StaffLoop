"""Request, sick-record, manager inbox and trace routes (SPEC/04_API.yaml, T06)."""

from __future__ import annotations

from datetime import date
from typing import Annotated, Any, Literal
from uuid import NAMESPACE_URL, UUID, uuid5

from fastapi import APIRouter, Depends
from fastapi import Request as HttpRequest
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, model_validator

from staffloop.application.absences.ports import MutationResult
from staffloop.application.absences.queries import (
    ListManagerInbox,
    ListMyRequests,
    ReadRequestTrace,
)
from staffloop.application.absences.workflow import (
    DecideRequest,
    RecordSickLeave,
    SubmitLeaveRequest,
)
from staffloop.interfaces.api.deps import (
    CsrfProtected,
    CurrentSession,
    IdempotencyKey,
    canonical_request_hash,
    get_clock,
    get_policies,
    get_uow_factory,
)

router = APIRouter(prefix="/api/v1", tags=["requests"])


class LeaveCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    absence_type: Literal[
        "annual",
        "unpaid",
        "maternity",
        "parental_paid",
        "parental_unpaid",
        "time_off",
    ]
    start_date: date
    end_date: date
    unit: Literal["calendar_days", "working_days", "hours"] | None = None
    reason: str | None = Field(default=None, max_length=1000)
    supporting_document_ids: list[UUID] = Field(default_factory=list, max_length=10)
    locale: Literal["ru", "ro", "en"] | None = None

    @model_validator(mode="after")
    def _dates_ordered(self) -> LeaveCreateRequest:
        if self.end_date < self.start_date:
            raise ValueError("end_date must not be before start_date")
        return self


class SickCertificate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    number: str = Field(min_length=1, max_length=64)
    issued_on: date
    issued_by: str | None = Field(default=None, max_length=200)
    document_id: UUID | None = None


class SickCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    start_date: date
    end_date: date
    medical_certificate: SickCertificate
    note: str | None = Field(default=None, max_length=1000)
    locale: Literal["ru", "ro", "en"] | None = None

    @model_validator(mode="after")
    def _dates_ordered(self) -> SickCreateRequest:
        if self.end_date < self.start_date:
            raise ValueError("end_date must not be before start_date")
        return self


class DecisionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: Literal["approve", "reject", "veto"]
    comment: str | None = Field(default=None, max_length=2000)
    alternative_id: str | None = None
    expected_version: int = Field(ge=0)
    delegation_id: UUID | None = None

    @model_validator(mode="after")
    def _comment_required(self) -> DecisionRequest:
        if self.decision in {"reject", "veto"} and not (self.comment or "").strip():
            raise ValueError("comment is required for reject and veto")
        return self


def _alternative_id(raw: object) -> str:
    return str(uuid5(NAMESPACE_URL, f"staffloop:alternative:{raw}"))


def _alternative_view(item: dict[str, object]) -> dict[str, object]:
    slack = float(str(item.get("coverage_slack", 0) or 0))
    return {
        "id": _alternative_id(item.get("alternative_id", "")),
        "rank": int(str(item.get("rank", 1))),
        "date_range": {
            "start_date": str(item.get("start_on", "")),
            "end_date": str(item.get("end_on", "")),
        },
        "days": float(str(item.get("charged_amount", 0) or 0)),
        "score": slack,
        "coverage_ok": slack >= 0,
        "balance_after": float(str(item.get("balance_impact", 0) or 0)),
        "reasons": [str(item.get("reason_code", ""))],
    }


def _trace_response(payload: dict[str, object]) -> dict[str, object]:
    raw_facts = payload.get("facts_snapshot")
    facts_items = raw_facts if isinstance(raw_facts, list) else []
    facts = {
        str(item.get("fact")): item.get("value") for item in facts_items if isinstance(item, dict)
    }
    raw_rules = payload.get("rules_evaluated")
    rules = raw_rules if isinstance(raw_rules, list) else []
    alternatives = payload.get("alternatives")
    alt_items = list(alternatives.get("items", [])) if isinstance(alternatives, dict) else []
    return {
        "request_id": payload.get("request_id"),
        "trace_id": payload.get("trace_id"),
        "policy_id": payload.get("policy_id"),
        "policy_version": payload.get("policy_version"),
        "facts_hash": payload.get("facts_hash"),
        "facts": facts,
        "rules_evaluated": [
            {
                "rule_id": item.get("rule_id"),
                "priority": item.get("priority"),
                "matched": item.get("matched"),
            }
            for item in rules
            if isinstance(item, dict)
        ],
        "outcome": payload.get("outcome"),
        "alternatives": [_alternative_view(item) for item in alt_items if isinstance(item, dict)],
        "explanation": payload.get("reason_code"),
        "created_at": payload.get("evaluated_at"),
        "replayable": True,
    }


def _meta(total: int) -> dict[str, int]:
    page_size = 20
    return {
        "page": 1,
        "page_size": page_size,
        "total": total,
        "pages": max(1, (total + page_size - 1) // page_size),
    }


def _json(result: MutationResult) -> JSONResponse:
    return JSONResponse(
        content=result.body,
        status_code=result.status_code,
        headers=dict(result.headers) or None,
    )


@router.post("/me/requests")
def me_requests_create(
    payload: LeaveCreateRequest,
    request: HttpRequest,
    current: CurrentSession,
    csrf: CsrfProtected,
    idempotency_key: IdempotencyKey,
    clock: Annotated[Any, Depends(get_clock)],
    uow_factory: Annotated[Any, Depends(get_uow_factory)],
    policies: Annotated[Any, Depends(get_policies)],
) -> JSONResponse:
    result = SubmitLeaveRequest(
        uow_factory,
        clock=clock,
        policies=policies,
    ).execute(
        actor_user_id=current.profile.user_id,
        absence_type_code=payload.absence_type,
        starts_on=payload.start_date,
        ends_on=payload.end_date,
        unit=payload.unit,
        reason=payload.reason,
        supporting_document_ids=tuple(payload.supporting_document_ids),
        idempotency_key=idempotency_key,
        request_hash=canonical_request_hash(
            "POST", request.url.path, payload.model_dump(mode="json")
        ),
        method="POST",
        path=request.url.path,
        request_id_header=request.state.request_id,
        request_id=request.state.request_id,
        correlation_id=request.state.correlation_id,
    )
    body = dict(result.body)
    raw_evaluation = body.get("evaluation")
    evaluation = dict(raw_evaluation) if isinstance(raw_evaluation, dict) else {}
    evaluation["alternatives"] = [
        _alternative_view(dict(item))
        for item in evaluation.get("alternatives", [])
        if isinstance(item, dict)
    ]
    evaluation["required_documents"] = []
    body["evaluation"] = evaluation
    result = type(result)(
        body=body,
        status_code=result.status_code,
        replayed=result.replayed,
        headers=result.headers,
    )
    return _json(result)


@router.get("/me/requests")
def me_requests_list(
    request: HttpRequest,
    current: CurrentSession,
    clock: Annotated[Any, Depends(get_clock)],
    uow_factory: Annotated[Any, Depends(get_uow_factory)],
    policies: Annotated[Any, Depends(get_policies)],
) -> dict[str, object]:
    items = ListMyRequests(
        uow_factory,
        clock=clock,
        policies=policies,
    ).execute(actor_user_id=current.profile.user_id, request_id=request.state.request_id)
    return {"items": list(items), "meta": _meta(len(items))}


@router.post("/me/sick")
def me_sick_create(
    payload: SickCreateRequest,
    request: HttpRequest,
    current: CurrentSession,
    csrf: CsrfProtected,
    idempotency_key: IdempotencyKey,
    clock: Annotated[Any, Depends(get_clock)],
    uow_factory: Annotated[Any, Depends(get_uow_factory)],
    policies: Annotated[Any, Depends(get_policies)],
) -> JSONResponse:
    result = RecordSickLeave(
        uow_factory,
        clock=clock,
        policies=policies,
    ).execute(
        actor_user_id=current.profile.user_id,
        starts_on=payload.start_date,
        ends_on=payload.end_date,
        certificate_number=payload.medical_certificate.number,
        certificate_issued_on=payload.medical_certificate.issued_on,
        certificate_document_id=payload.medical_certificate.document_id,
        note=payload.note,
        idempotency_key=idempotency_key,
        request_hash=canonical_request_hash(
            "POST", request.url.path, payload.model_dump(mode="json")
        ),
        method="POST",
        path=request.url.path,
        request_id_header=request.state.request_id,
        request_id=request.state.request_id,
        correlation_id=request.state.correlation_id,
    )
    return _json(result)


@router.get("/manager/inbox")
def manager_inbox(
    request: HttpRequest,
    current: CurrentSession,
    clock: Annotated[Any, Depends(get_clock)],
    uow_factory: Annotated[Any, Depends(get_uow_factory)],
    policies: Annotated[Any, Depends(get_policies)],
) -> dict[str, object]:
    items = ListManagerInbox(
        uow_factory,
        clock=clock,
        policies=policies,
    ).execute(actor_user_id=current.profile.user_id, request_id=request.state.request_id)
    shaped = []
    for item in items:
        raw_alternatives = item.get("alternatives")
        alternatives = raw_alternatives if isinstance(raw_alternatives, list) else []
        shaped.append(
            {
                "request": item["request"],
                "approval": item["approval"],
                "alternatives": [
                    _alternative_view(dict(alt)) for alt in alternatives if isinstance(alt, dict)
                ],
                "trace_id": item.get("trace_id"),
            }
        )
    return {"items": shaped, "meta": _meta(len(shaped))}


@router.post("/manager/requests/{request_id}/decide")
def manager_request_decide(
    request_id: UUID,
    payload: DecisionRequest,
    request: HttpRequest,
    current: CurrentSession,
    csrf: CsrfProtected,
    idempotency_key: IdempotencyKey,
    clock: Annotated[Any, Depends(get_clock)],
    uow_factory: Annotated[Any, Depends(get_uow_factory)],
    policies: Annotated[Any, Depends(get_policies)],
) -> JSONResponse:
    result = DecideRequest(
        uow_factory,
        clock=clock,
        policies=policies,
    ).execute(
        actor_user_id=current.profile.user_id,
        request_id=request_id,
        decision=payload.decision,
        comment=payload.comment,
        alternative_id=payload.alternative_id,
        expected_version=payload.expected_version,
        idempotency_key=idempotency_key,
        request_hash=canonical_request_hash(
            "POST", request.url.path, payload.model_dump(mode="json")
        ),
        method="POST",
        path=request.url.path,
        request_id_header=request.state.request_id,
        correlation_id=request.state.correlation_id,
    )
    return _json(result)


@router.get("/requests/{request_id}/trace")
def request_trace_read(
    request_id: UUID,
    request: HttpRequest,
    current: CurrentSession,
    clock: Annotated[Any, Depends(get_clock)],
    uow_factory: Annotated[Any, Depends(get_uow_factory)],
    policies: Annotated[Any, Depends(get_policies)],
) -> dict[str, object]:
    view = ReadRequestTrace(
        uow_factory,
        clock=clock,
        policies=policies,
    ).execute(
        actor_user_id=current.profile.user_id,
        request_id=request_id,
        correlation_id=request.state.request_id,
    )
    return _trace_response(dict(view.trace))
