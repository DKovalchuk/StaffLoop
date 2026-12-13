"""Natural-language leave intake.

The model only proposes a structured draft. The server validates the shape, never creates a
request, and never lets the model decide balance, coverage, eligibility or approval. Any
provider failure or invalid output degrades to the structured form; the deterministic core is
unaffected (SPEC/08 offline_guard, AC-07).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from staffloop.application.ports.identity import ApplicationError
from staffloop.application.ports.llm import (
    LlmInvalidOutput,
    LlmPermanentError,
    LlmPort,
    LlmRequest,
    LlmUnavailable,
)
from staffloop.core.clock import Clock

LEAVE_TYPES = ("annual", "unpaid", "maternity", "parental_paid", "parental_unpaid", "time_off")
NL_RESPONSE_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["absence_type", "start_date", "end_date", "unit", "confidence"],
    "properties": {
        "absence_type": {"type": "string", "enum": list(LEAVE_TYPES)},
        "start_date": {"type": "string", "format": "date"},
        "end_date": {"type": "string", "format": "date"},
        "unit": {
            "type": ["string", "null"],
            "enum": ["calendar_days", "working_days", "hours", None],
        },
        "reason": {"type": ["string", "null"], "maxLength": 1000},
        "confidence": {"type": "number", "minimum": 0, "maximum": 1},
    },
}
_SYSTEM_PROMPT = (
    "You extract a leave draft from the employee's text. Return only JSON matching the "
    "schema. Use the server date as today. Do not decide whether the leave is approved, "
    "eligible, covered or affordable; those facts are computed by the server. If the text "
    "does not contain a leave request, return the closest valid draft with low confidence."
)


class NlDraftPayload(BaseModel):
    """Validated shape of the model's draft."""

    model_config = ConfigDict(extra="forbid")

    absence_type: Literal[
        "annual", "unpaid", "maternity", "parental_paid", "parental_unpaid", "time_off"
    ]
    start_date: date
    end_date: date
    unit: Literal["calendar_days", "working_days", "hours"] | None = None
    reason: str | None = Field(default=None, max_length=1000)
    confidence: float = Field(ge=0, le=1)

    @model_validator(mode="after")
    def _ordered(self) -> NlDraftPayload:
        if self.end_date < self.start_date:
            raise ValueError("end_date must not be before start_date")
        return self


@dataclass(frozen=True, slots=True)
class DraftLeave:
    absence_type: str
    start_date: date
    end_date: date
    unit: str | None
    reason: str | None
    confidence: float


@dataclass(frozen=True, slots=True)
class DraftOutcome:
    draft: DraftLeave | None
    degraded: bool
    source: Literal["llm", "offline"]
    warnings: tuple[dict[str, str], ...] = ()


class DraftLeaveFromText:
    """One typed LLM call with a graceful deterministic fallback."""

    def __init__(self, llm: LlmPort, *, clock: Clock) -> None:
        self._llm = llm
        self._clock = clock

    def execute(
        self,
        *,
        text: str,
        locale: str = "ru",
        request_id: str | None = None,
        correlation_id: UUID | None = None,
    ) -> DraftOutcome:
        normalized = text.strip()
        if not normalized:
            raise ApplicationError("validation_failed", status=422)
        if len(normalized) > 2000:
            raise ApplicationError("validation_failed", status=422)
        today = self._clock.today().isoformat()
        request = LlmRequest(
            operation="nl_intake",
            system_prompt=f"{_SYSTEM_PROMPT} Server date: {today}. Locale: {locale}.",
            user_prompt=normalized,
            response_schema=NL_RESPONSE_SCHEMA,
            locale=locale,
            request_id=request_id,
            correlation_id=correlation_id,
            max_output_tokens=512,
        )
        try:
            result = self._llm.complete(request)
        except (LlmUnavailable, LlmPermanentError):
            return DraftOutcome(
                draft=None, degraded=True, source="offline", warnings=(_warning("ai_offline"),)
            )
        except LlmInvalidOutput:
            return DraftOutcome(
                draft=None,
                degraded=True,
                source="offline",
                warnings=(_warning("ai_invalid_output"),),
            )
        try:
            payload = NlDraftPayload.model_validate(result.payload)
        except ValidationError:
            return DraftOutcome(
                draft=None,
                degraded=True,
                source="offline",
                warnings=(_warning("ai_invalid_output"),),
            )
        return DraftOutcome(
            draft=DraftLeave(
                absence_type=payload.absence_type,
                start_date=payload.start_date,
                end_date=payload.end_date,
                unit=payload.unit,
                reason=payload.reason,
                confidence=payload.confidence,
            ),
            degraded=False,
            source="llm",
        )


def _warning(code: str) -> dict[str, str]:
    return {"code": code}
