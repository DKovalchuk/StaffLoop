"""Provider-agnostic LLM port.

The application passes a typed request with a JSON schema; the adapter returns a validated
payload. The domain never sees a prompt, a model name, a token count or a vendor type.
Prompts are never logged (``LOG_LLM=0``); the adapter only logs bounded metadata.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, Protocol
from uuid import UUID

from staffloop.domain.shared.errors import DomainError


class LlmUnavailable(DomainError):
    """The provider is offline, open-circuited or over its bulkhead; use the fallback."""

    code = "ai_unavailable"


class LlmTimeout(LlmUnavailable):
    code = "llm_timeout"


class LlmTransientError(LlmUnavailable):
    """Retryable provider failure (timeout, 429, 5xx, connection reset)."""

    code = "llm_transient"

    def __init__(
        self,
        code: str | None = None,
        *,
        retry_after: float | None = None,
    ) -> None:
        self.retry_after = retry_after
        super().__init__(code)


class LlmPermanentError(DomainError):
    """Non-retryable provider failure (4xx other than 429)."""

    code = "llm_permanent"


class LlmInvalidOutput(DomainError):
    """The provider returned text that is not the requested structured payload."""

    code = "llm_invalid_output"


@dataclass(frozen=True, slots=True)
class LlmRequest:
    """One typed structured-output request."""

    operation: str
    system_prompt: str
    user_prompt: str = field(repr=False)
    response_schema: Mapping[str, Any]
    locale: str = "ru"
    request_id: str | None = None
    correlation_id: UUID | None = None
    max_output_tokens: int = 2048


@dataclass(frozen=True, slots=True)
class LlmResult:
    """A validated structured payload plus bounded provider metadata."""

    payload: Mapping[str, Any]
    provider: str
    model: str | None = None
    degraded: bool = False


class LlmPort(Protocol):
    """A synchronous structured-output provider."""

    def complete(self, request: LlmRequest) -> LlmResult: ...
