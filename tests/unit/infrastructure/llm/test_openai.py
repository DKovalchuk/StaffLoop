"""OpenAI-compatible adapter: structured output, error translation and the offline guard."""

from __future__ import annotations

import json
from typing import Any
from uuid import uuid4

import httpx
import pytest

from staffloop.application.ports.llm import (
    LlmInvalidOutput,
    LlmPermanentError,
    LlmRequest,
    LlmTimeout,
    LlmTransientError,
    LlmUnavailable,
)
from staffloop.infrastructure.llm.openai import OpenAiCompatibleLlm

pytestmark = pytest.mark.unit

SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["absence_type", "start_date", "end_date"],
    "properties": {
        "absence_type": {"type": "string"},
        "start_date": {"type": "string"},
        "end_date": {"type": "string"},
    },
}
PAYLOAD = {"absence_type": "annual", "start_date": "2026-08-10", "end_date": "2026-08-12"}


def request() -> LlmRequest:
    return LlmRequest(
        operation="nl_intake",
        system_prompt="Return a leave draft.",
        user_prompt="I want leave next week",
        response_schema=SCHEMA,
        request_id="req-12345678",
        correlation_id=uuid4(),
    )


def adapter(handler: Any, **overrides: object) -> OpenAiCompatibleLlm:
    client = httpx.Client(transport=httpx.MockTransport(handler))
    values: dict[str, object] = {
        "base_url": "https://llm.example.invalid/v1",
        "api_key": "test-key",
        "model": "test-model",
        "client": client,
    }
    values.update(overrides)
    return OpenAiCompatibleLlm(**values)  # type: ignore[arg-type]


def completion(content: str) -> httpx.Response:
    return httpx.Response(
        200,
        json={"choices": [{"message": {"content": content}}]},
    )


def test_valid_structured_output_is_returned() -> None:
    llm = adapter(lambda request: completion(json.dumps(PAYLOAD)))
    result = llm.complete(request())
    assert result.payload == PAYLOAD
    assert result.provider == "openai_compatible"
    assert result.model == "test-model"
    assert result.degraded is False


def test_invalid_json_and_schema_are_typed_failures() -> None:
    with pytest.raises(LlmInvalidOutput):
        adapter(lambda request: completion("not json")).complete(request())
    with pytest.raises(LlmInvalidOutput):
        adapter(lambda request: completion(json.dumps({"absence_type": "annual"}))).complete(
            request()
        )


def test_429_and_5xx_are_transient_and_respect_retry_after() -> None:
    with pytest.raises(LlmTransientError) as limited:
        adapter(lambda request: httpx.Response(429, headers={"Retry-After": "7"})).complete(
            request()
        )
    assert limited.value.retry_after == 7.0
    with pytest.raises(LlmTransientError):
        adapter(lambda request: httpx.Response(503)).complete(request())


def test_other_4xx_is_permanent() -> None:
    with pytest.raises(LlmPermanentError):
        adapter(lambda request: httpx.Response(400)).complete(request())


def test_timeout_and_connection_errors_are_transient() -> None:
    def timeout(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("slow", request=request)

    with pytest.raises(LlmTimeout):
        adapter(timeout).complete(request())

    def broken(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("down", request=request)

    with pytest.raises(LlmTransientError):
        adapter(broken).complete(request())


def test_offline_guard_blocks_before_any_request() -> None:
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return completion(json.dumps(PAYLOAD))

    with pytest.raises(LlmUnavailable):
        adapter(handler, offline=True).complete(request())
    assert calls == 0
