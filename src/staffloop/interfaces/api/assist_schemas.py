"""Schemas for the natural-language leave draft endpoint (SPEC/04)."""

from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class NaturalLanguageDraftRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str = Field(min_length=1, max_length=2000)
    locale: Literal["ru", "ro", "en"] = "ru"


class NaturalLanguageDraft(BaseModel):
    absence_type: Literal[
        "annual", "unpaid", "maternity", "parental_paid", "parental_unpaid", "time_off"
    ]
    start_date: date
    end_date: date
    unit: Literal["calendar_days", "working_days", "hours"] | None = None
    reason: str | None = None
    confidence: float = Field(ge=0, le=1)


class NaturalLanguageWarning(BaseModel):
    code: str
    field: str | None = None


class NaturalLanguageDraftResponse(BaseModel):
    degraded: bool
    form_hint: Literal["edit_draft", "structured_form"]
    draft: NaturalLanguageDraft | None = None
    warnings: list[NaturalLanguageWarning] = Field(default_factory=list)
    source: Literal["llm", "offline"]
