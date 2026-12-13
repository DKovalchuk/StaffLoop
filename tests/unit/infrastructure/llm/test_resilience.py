"""LLM resilience: transient-only retry, circuit breaker, half-open probe and bulkhead."""

from __future__ import annotations

from uuid import uuid4

import pytest
from structlog.testing import capture_logs

from staffloop.application.ports.llm import (
    LlmInvalidOutput,
    LlmRequest,
    LlmResult,
    LlmTransientError,
    LlmUnavailable,
)
from staffloop.infrastructure.llm.resilience import CircuitBreaker, CircuitState, ResilientLlm

pytestmark = pytest.mark.unit


class FakeInner:
    provider = "fake"

    def __init__(self, outcomes: list[object]) -> None:
        self._outcomes = outcomes
        self.calls = 0

    def complete(self, request: LlmRequest) -> LlmResult:
        self.calls += 1
        outcome = self._outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


def request() -> LlmRequest:
    return LlmRequest(
        operation="nl_intake",
        system_prompt="system",
        user_prompt="text",
        response_schema={"type": "object"},
        correlation_id=uuid4(),
    )


def test_transient_failures_are_retried_with_full_jitter() -> None:
    inner = FakeInner(
        [
            LlmTransientError("llm_transient"),
            LlmTransientError("llm_transient"),
            LlmResult(payload={"ok": True}, provider="fake", model="m"),
        ]
    )
    sleeps: list[float] = []
    llm = ResilientLlm(inner, sleep=sleeps.append, rand=lambda: 0.5)
    result = llm.complete(request())
    assert result.payload == {"ok": True}
    assert inner.calls == 3
    assert len(sleeps) == 2
    assert all(0 < delay <= 8 for delay in sleeps)


def test_retry_after_is_respected() -> None:
    inner = FakeInner(
        [
            LlmTransientError("llm_transient", retry_after=7),
            LlmResult(payload={"ok": True}, provider="fake"),
        ]
    )
    sleeps: list[float] = []
    llm = ResilientLlm(inner, sleep=sleeps.append)
    llm.complete(request())
    assert sleeps == [7.0]


def test_retry_exhaustion_opens_the_circuit() -> None:
    inner = FakeInner([LlmTransientError("llm_transient") for _ in range(3)])
    breaker = CircuitBreaker(target="test", failure_threshold=3)
    llm = ResilientLlm(inner, sleep=lambda _: None, breaker=breaker)
    with pytest.raises(LlmTransientError):
        llm.complete(request())
    assert inner.calls == 3
    with pytest.raises(LlmUnavailable) as open_error:
        llm.complete(request())
    assert open_error.value.code == "circuit_open"
    assert inner.calls == 3


def test_half_open_probe_closes_after_cooldown() -> None:
    now = [1000.0]
    breaker = CircuitBreaker(
        target="test",
        failure_threshold=1,
        cooldown_seconds=30,
        monotonic=lambda: now[0],
    )
    failing = FakeInner([LlmTransientError("llm_transient")])
    llm = ResilientLlm(failing, sleep=lambda _: None, breaker=breaker)
    with pytest.raises(LlmUnavailable):
        llm.complete(request())
    assert breaker.state is CircuitState.OPEN

    now[0] += 31
    succeeding = FakeInner([LlmResult(payload={"ok": True}, provider="fake")])
    llm = ResilientLlm(succeeding, sleep=lambda _: None, breaker=breaker)
    assert llm.complete(request()).payload == {"ok": True}
    assert breaker.state is CircuitState.CLOSED


def test_bulkhead_rejects_when_all_slots_are_taken() -> None:
    llm = ResilientLlm(
        FakeInner([LlmResult(payload={}, provider="fake")]),
        max_concurrency=1,
        acquire_timeout=0,
    )
    assert llm._bulkhead.acquire(blocking=False)  # type: ignore[attr-defined]
    try:
        with pytest.raises(LlmUnavailable) as full:
            llm.complete(request())
        assert full.value.code == "bulkhead_full"
    finally:
        llm._bulkhead.release()  # type: ignore[attr-defined]


def test_invalid_output_is_not_retried() -> None:
    inner = FakeInner([LlmInvalidOutput("llm_invalid_output")])
    llm = ResilientLlm(inner, sleep=lambda _: None)
    with pytest.raises(LlmInvalidOutput):
        llm.complete(request())
    assert inner.calls == 1


def test_log_llm_levels_carry_correlation_without_prompts_by_default() -> None:
    correlation_id = uuid4()

    def completion() -> LlmResult:
        return LlmResult(payload={"ok": True}, provider="fake", model="m")

    request = LlmRequest(
        operation="nl_intake",
        system_prompt="secret-system",
        user_prompt="secret-user",
        response_schema={"type": "object"},
        request_id="llm-request-0001",
        correlation_id=correlation_id,
    )
    with capture_logs() as logs:
        ResilientLlm(FakeInner([completion()]), log_llm=0).complete(request)
    assert [entry for entry in logs if entry["event"].startswith("llm.")] == []

    with capture_logs() as logs:
        ResilientLlm(FakeInner([completion()]), log_llm=1).complete(request)
    call = next(entry for entry in logs if entry["event"] == "llm.call")
    assert call["correlation_id"] == str(correlation_id)
    assert call["request_id"] == "llm-request-0001"
    assert "secret-system" not in str(call)
    assert "secret-user" not in str(call)

    with capture_logs() as logs:
        ResilientLlm(FakeInner([completion()]), log_llm=2).complete(request)
    prompt = next(entry for entry in logs if entry["event"] == "llm.prompt")
    assert prompt["user_prompt"] == "secret-user"
    assert prompt["correlation_id"] == str(correlation_id)
    assert any(entry["event"] == "llm.completion" for entry in logs)
