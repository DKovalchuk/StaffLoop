"""Natural-language leave draft endpoint (SPEC/04, T11e/AC-07)."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request

from staffloop.application.ai.nl_intake import DraftLeaveFromText
from staffloop.application.ports.identity import RateLimited, UnitOfWorkFactory
from staffloop.domain.platform.audit import AuditRecord
from staffloop.interfaces.api.assist_schemas import (
    NaturalLanguageDraft,
    NaturalLanguageDraftRequest,
    NaturalLanguageDraftResponse,
    NaturalLanguageWarning,
)
from staffloop.interfaces.api.deps import CurrentSession, get_clock, get_uow_factory

router = APIRouter(prefix="/api/v1", tags=["me"])

NL_RATE_LIMIT = 20
NL_RATE_WINDOW_SECONDS = 3600


@router.post("/me/requests/assist", response_model=NaturalLanguageDraftResponse)
def me_requests_assist(
    payload: NaturalLanguageDraftRequest,
    request: Request,
    current: CurrentSession,
    clock: Annotated[Any, Depends(get_clock)],
    uow_factory: Annotated[UnitOfWorkFactory, Depends(get_uow_factory)],
) -> NaturalLanguageDraftResponse:
    now = clock.now()
    key = f"nl:{current.profile.user_id}"
    retry_after = request.app.state.ai_limiter.retry_after(
        key=key,
        limit=NL_RATE_LIMIT,
        window_seconds=NL_RATE_WINDOW_SECONDS,
        now=now,
    )
    if retry_after is not None:
        raise RateLimited(retry_after)
    request.app.state.ai_limiter.record(key=key, now=now)

    outcome = DraftLeaveFromText(request.app.state.llm, clock=clock).execute(
        text=payload.text,
        locale=payload.locale,
        request_id=request.state.request_id,
        correlation_id=request.state.correlation_id,
    )
    with uow_factory() as uow:
        uow.audit.append(
            AuditRecord(
                organization_id=current.profile.organization_id,
                action="ai.nl_intake",
                entity_type="ai_intake",
                actor_type="user",
                actor_user_id=current.profile.user_id,
                actor_role=current.profile.primary_role_code,
                occurred_at=now,
                outcome="success",
                request_id=request.state.request_id,
                correlation_id=request.state.correlation_id,
                after_state={
                    "degraded": outcome.degraded,
                    "source": outcome.source,
                    "warning_codes": [warning["code"] for warning in outcome.warnings],
                },
            )
        )
        uow.commit()

    if outcome.draft is None:
        return NaturalLanguageDraftResponse(
            degraded=True,
            form_hint="structured_form",
            draft=None,
            warnings=[NaturalLanguageWarning(**warning) for warning in outcome.warnings],
            source="offline",
        )
    return NaturalLanguageDraftResponse(
        degraded=False,
        form_hint="edit_draft",
        draft=NaturalLanguageDraft(
            absence_type=outcome.draft.absence_type,
            start_date=outcome.draft.start_date,
            end_date=outcome.draft.end_date,
            unit=outcome.draft.unit,
            reason=outcome.draft.reason,
            confidence=outcome.draft.confidence,
        ),
        warnings=[],
        source="llm",
    )
