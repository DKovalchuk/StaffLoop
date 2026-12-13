"""Offline provider: never makes an outbound call."""

from __future__ import annotations

from staffloop.application.ports.llm import LlmPort, LlmRequest, LlmResult, LlmUnavailable


class OfflineLlm(LlmPort):
    """The offline/degraded provider used when AI is disabled or the circuit is open."""

    provider = "offline"

    def complete(self, request: LlmRequest) -> LlmResult:
        raise LlmUnavailable("ai_offline")
