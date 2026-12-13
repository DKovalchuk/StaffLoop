"""OpenAI-compatible structured-output adapter.

The adapter uses the chat-completions JSON-schema response format, validates the payload
against the caller's schema and translates failures into the port's typed errors. It never
logs the prompt or completion.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any

import httpx
from jsonschema import ValidationError, validate

from staffloop.application.ports.llm import (
    LlmInvalidOutput,
    LlmPermanentError,
    LlmPort,
    LlmRequest,
    LlmResult,
    LlmTimeout,
    LlmTransientError,
    LlmUnavailable,
)

RETRY_AFTER_HEADER = "Retry-After"


class OpenAiCompatibleLlm(LlmPort):
    """One OpenAI-compatible provider, configured by base URL, model and key."""

    provider = "openai_compatible"

    def __init__(
        self,
        *,
        base_url: str,
        api_key: str,
        model: str,
        timeout_seconds: float = 60,
        client: httpx.Client | None = None,
        offline: bool = False,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._api_key = api_key
        self._model = model
        self._timeout = timeout_seconds
        self._client = client
        self._offline = offline

    def complete(self, request: LlmRequest) -> LlmResult:
        if self._offline:
            raise LlmUnavailable("ai_offline")
        body = {
            "model": self._model,
            "messages": [
                {"role": "system", "content": request.system_prompt},
                {"role": "user", "content": request.user_prompt},
            ],
            "temperature": 0,
            "max_tokens": request.max_output_tokens,
            "response_format": {
                "type": "json_schema",
                "json_schema": {
                    "name": request.operation,
                    "schema": dict(request.response_schema),
                    "strict": True,
                },
            },
        }
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }
        if request.request_id:
            headers["X-Request-ID"] = request.request_id
        if request.correlation_id:
            headers["X-Correlation-ID"] = str(request.correlation_id)
        try:
            response = self._send(body, headers)
        except httpx.TimeoutException as error:
            raise LlmTimeout("llm_timeout") from error
        except httpx.HTTPError as error:
            raise LlmTransientError("llm_transient") from error
        if response.status_code == 429:
            raise LlmTransientError(
                "llm_transient",
                retry_after=_retry_after(response.headers.get(RETRY_AFTER_HEADER)),
            )
        if response.status_code >= 500:
            raise LlmTransientError(
                "llm_transient",
                retry_after=_retry_after(response.headers.get(RETRY_AFTER_HEADER)),
            )
        if response.status_code >= 400:
            raise LlmPermanentError("llm_permanent")
        try:
            data = response.json()
            content = data["choices"][0]["message"]["content"]
            payload = json.loads(content)
            validate(instance=payload, schema=dict(request.response_schema))
        except (KeyError, IndexError, TypeError, json.JSONDecodeError, ValidationError) as error:
            raise LlmInvalidOutput("llm_invalid_output") from error
        if not isinstance(payload, dict):
            raise LlmInvalidOutput("llm_invalid_output")
        return LlmResult(
            payload=payload,
            provider=self.provider,
            model=self._model,
            degraded=False,
        )

    def _send(self, body: Mapping[str, Any], headers: Mapping[str, str]) -> httpx.Response:
        url = f"{self._base_url}/chat/completions"
        if self._client is not None:
            return self._client.post(url, json=body, headers=headers)
        timeout = httpx.Timeout(self._timeout, connect=3.0, read=min(15.0, self._timeout))
        with httpx.Client(timeout=timeout) as client:
            return client.post(url, json=body, headers=headers)


def _retry_after(value: str | None) -> float | None:
    if value is None:
        return None
    try:
        return max(0.0, float(value))
    except ValueError:
        return None


def load_response(content: str) -> Mapping[str, Any]:
    """Test helper: parse a raw completion content string."""
    return json.loads(content)
