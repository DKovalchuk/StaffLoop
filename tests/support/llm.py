"""Test doubles for the LLM port; no network calls."""

from __future__ import annotations

from dataclasses import dataclass, field

from staffloop.application.ports.llm import LlmPort, LlmRequest, LlmResult


@dataclass
class FakeLlm(LlmPort):
    """Return a fixed payload or raise a configured error."""

    payload: dict[str, object] = field(default_factory=dict)
    result: LlmResult | None = None
    error: Exception | None = None
    requests: list[LlmRequest] = field(default_factory=list)

    def complete(self, request: LlmRequest) -> LlmResult:
        self.requests.append(request)
        if self.error is not None:
            raise self.error
        if self.result is not None:
            return self.result
        return LlmResult(payload=self.payload, provider="fake", model="fake-model")
