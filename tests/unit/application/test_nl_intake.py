"""Natural-language intake: structured draft, offline fallback and no side effects."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest

from staffloop.application.ai.nl_intake import DraftLeaveFromText
from staffloop.application.ports.identity import ApplicationError
from staffloop.application.ports.llm import LlmInvalidOutput, LlmUnavailable
from staffloop.core.clock import FixedClock
from tests.support.llm import FakeLlm

pytestmark = pytest.mark.unit

DEMO = FixedClock(datetime(2026, 6, 15, 9, 0, tzinfo=ZoneInfo("Europe/Chisinau")))
GOLDEN = Path(__file__).resolve().parents[2] / "golden" / "llm" / "nl_intake_01.json"


def test_valid_structured_output_becomes_a_draft() -> None:
    golden = json.loads(GOLDEN.read_text(encoding="utf-8"))
    llm = FakeLlm(payload=golden["payload"])
    outcome = DraftLeaveFromText(llm, clock=DEMO).execute(
        text=golden["input"], locale=golden["locale"], request_id="nl-test-0001"
    )
    assert outcome.degraded is False
    assert outcome.source == "llm"
    assert outcome.draft is not None
    assert outcome.draft.absence_type == "annual"
    assert outcome.draft.start_date.isoformat() == "2026-08-10"
    assert outcome.draft.end_date.isoformat() == "2026-08-12"
    assert len(llm.requests) == 1
    assert "2026-06-15" in llm.requests[0].system_prompt


def test_offline_provider_degrades_to_the_form() -> None:
    llm = FakeLlm(error=LlmUnavailable("ai_offline"))
    outcome = DraftLeaveFromText(llm, clock=DEMO).execute(text="I need leave", locale="en")
    assert outcome.degraded is True
    assert outcome.draft is None
    assert outcome.source == "offline"
    assert outcome.warnings[0]["code"] == "ai_offline"


def test_invalid_model_output_degrades_to_the_form() -> None:
    llm = FakeLlm(error=LlmInvalidOutput("llm_invalid_output"))
    outcome = DraftLeaveFromText(llm, clock=DEMO).execute(text="I need leave", locale="en")
    assert outcome.degraded is True
    assert outcome.warnings[0]["code"] == "ai_invalid_output"


def test_invalid_dates_degrade_to_the_form() -> None:
    llm = FakeLlm(
        payload={
            "absence_type": "annual",
            "start_date": "2026-08-12",
            "end_date": "2026-08-10",
            "unit": "calendar_days",
            "confidence": 0.8,
        }
    )
    outcome = DraftLeaveFromText(llm, clock=DEMO).execute(text="leave", locale="en")
    assert outcome.degraded is True
    assert outcome.draft is None


def test_empty_text_is_rejected() -> None:
    with pytest.raises(ApplicationError):
        DraftLeaveFromText(FakeLlm(), clock=DEMO).execute(text="   ", locale="en")


def test_correlation_id_is_forwarded_to_the_llm_request() -> None:
    correlation_id = uuid4()
    llm = FakeLlm(payload={})
    DraftLeaveFromText(llm, clock=DEMO).execute(
        text="leave", locale="en", correlation_id=correlation_id
    )
    assert llm.requests[0].correlation_id == correlation_id
