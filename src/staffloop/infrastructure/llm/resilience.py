"""Resilience decorator for the LLM port: retry, circuit breaker, timeout budget, bulkhead.

RELIABILITY.md: transient-only retry (max three attempts, exponential full jitter, respect
Retry-After), five failures open the circuit for 30 seconds, one half-open probe, and a
four-call LLM bulkhead. The decorator returns typed failures; the caller chooses the offline
fallback.
"""

from __future__ import annotations

import random
import threading
import time
from collections.abc import Callable
from enum import StrEnum

import structlog
from prometheus_client import Counter, Gauge

from staffloop.application.ports.llm import (
    LlmPort,
    LlmRequest,
    LlmResult,
    LlmTimeout,
    LlmTransientError,
    LlmUnavailable,
)

LLM_CALLS = Counter(
    "staffloop_llm_calls_total",
    "LLM calls by provider, operation and outcome",
    ["provider", "operation", "outcome"],
)
LLM_RETRIES = Counter(
    "staffloop_llm_retries_total",
    "Transient LLM failures retried",
    ["provider", "operation"],
)
LLM_CIRCUIT = Gauge(
    "staffloop_circuit_state",
    "0 closed, 1 half-open, 2 open",
    ["target"],
)

DEFAULT_MAX_ATTEMPTS = 3
DEFAULT_BASE_DELAY = 0.5
DEFAULT_MAX_DELAY = 8.0
DEFAULT_FAILURE_THRESHOLD = 5
DEFAULT_COOLDOWN_SECONDS = 30.0
DEFAULT_HALF_OPEN_MAX_CALLS = 1


class CircuitState(StrEnum):
    CLOSED = "closed"
    HALF_OPEN = "half_open"
    OPEN = "open"


class CircuitBreaker:
    """Process-local circuit breaker; one demo process is sufficient."""

    def __init__(
        self,
        *,
        target: str,
        failure_threshold: int = DEFAULT_FAILURE_THRESHOLD,
        cooldown_seconds: float = DEFAULT_COOLDOWN_SECONDS,
        half_open_max_calls: int = DEFAULT_HALF_OPEN_MAX_CALLS,
        monotonic: Callable[[], float] = time.monotonic,
    ) -> None:
        self._target = target
        self._failure_threshold = failure_threshold
        self._cooldown = cooldown_seconds
        self._half_open_max_calls = half_open_max_calls
        self._monotonic = monotonic
        self._lock = threading.Lock()
        self._state = CircuitState.CLOSED
        self._failures = 0
        self._opened_at = 0.0
        self._half_open_calls = 0
        self._set_metric()

    @property
    def state(self) -> CircuitState:
        with self._lock:
            return self._state

    def allow(self) -> bool:
        with self._lock:
            if self._state is CircuitState.CLOSED:
                return True
            if self._state is CircuitState.OPEN:
                if self._monotonic() - self._opened_at < self._cooldown:
                    return False
                self._state = CircuitState.HALF_OPEN
                self._half_open_calls = 0
                self._set_metric()
            if self._half_open_calls >= self._half_open_max_calls:
                return False
            self._half_open_calls += 1
            return True

    def record_success(self) -> None:
        with self._lock:
            self._state = CircuitState.CLOSED
            self._failures = 0
            self._half_open_calls = 0
            self._set_metric()

    def record_failure(self) -> None:
        with self._lock:
            self._failures += 1
            if self._state is CircuitState.HALF_OPEN or (self._failures >= self._failure_threshold):
                self._state = CircuitState.OPEN
                self._opened_at = self._monotonic()
            self._set_metric()

    def _set_metric(self) -> None:
        value = {
            CircuitState.CLOSED: 0,
            CircuitState.HALF_OPEN: 1,
            CircuitState.OPEN: 2,
        }[self._state]
        LLM_CIRCUIT.labels(target=self._target).set(value)


class ResilientLlm(LlmPort):
    """Retry + circuit breaker + bulkhead around one provider."""

    def __init__(
        self,
        inner: LlmPort,
        *,
        target: str = "llm_provider",
        max_attempts: int = DEFAULT_MAX_ATTEMPTS,
        base_delay: float = DEFAULT_BASE_DELAY,
        max_delay: float = DEFAULT_MAX_DELAY,
        max_concurrency: int = 4,
        acquire_timeout: float = 1.0,
        log_llm: int = 0,
        breaker: CircuitBreaker | None = None,
        sleep: Callable[[float], None] = time.sleep,
        rand: Callable[[], float] = random.random,
    ) -> None:
        self._inner = inner
        self._max_attempts = max_attempts
        self._base_delay = base_delay
        self._max_delay = max_delay
        self._bulkhead = threading.BoundedSemaphore(max_concurrency)
        self._acquire_timeout = acquire_timeout
        self._log_llm = log_llm
        self._breaker = breaker or CircuitBreaker(target=target)
        self._sleep = sleep
        self._rand = rand
        self._logger = structlog.get_logger(__name__)

    def complete(self, request: LlmRequest) -> LlmResult:
        provider = getattr(self._inner, "provider", "unknown")
        started = time.monotonic()
        if not self._breaker.allow():
            LLM_CALLS.labels(
                provider=provider, operation=request.operation, outcome="circuit_open"
            ).inc()
            raise LlmUnavailable("circuit_open")
        if not self._bulkhead.acquire(timeout=self._acquire_timeout):
            LLM_CALLS.labels(
                provider=provider, operation=request.operation, outcome="bulkhead_full"
            ).inc()
            raise LlmUnavailable("bulkhead_full")
        try:
            attempt = 0
            while True:
                try:
                    result = self._inner.complete(request)
                except (LlmTransientError, LlmTimeout) as error:
                    attempt += 1
                    self._breaker.record_failure()
                    LLM_RETRIES.labels(provider=provider, operation=request.operation).inc()
                    if attempt >= self._max_attempts:
                        LLM_CALLS.labels(
                            provider=provider,
                            operation=request.operation,
                            outcome="transient_failure",
                        ).inc()
                        raise
                    if self._breaker.state is CircuitState.OPEN:
                        LLM_CALLS.labels(
                            provider=provider,
                            operation=request.operation,
                            outcome="circuit_open",
                        ).inc()
                        raise LlmUnavailable("circuit_open") from error
                    delay = self._delay(attempt, getattr(error, "retry_after", None))
                    self._logger.info(
                        "llm.retry",
                        operation=request.operation,
                        provider=provider,
                        request_id=request.request_id,
                        correlation_id=(
                            str(request.correlation_id) if request.correlation_id else None
                        ),
                        attempt=attempt,
                        delay_seconds=round(delay, 3),
                    )
                    self._sleep(delay)
                    continue
                except LlmUnavailable:
                    self._breaker.record_failure()
                    LLM_CALLS.labels(
                        provider=provider, operation=request.operation, outcome="unavailable"
                    ).inc()
                    raise
                self._breaker.record_success()
                LLM_CALLS.labels(
                    provider=provider, operation=request.operation, outcome="success"
                ).inc()
                if self._log_llm >= 1:
                    self._logger.info(
                        "llm.call",
                        operation=request.operation,
                        provider=provider,
                        model=result.model,
                        request_id=request.request_id,
                        correlation_id=(
                            str(request.correlation_id) if request.correlation_id else None
                        ),
                        outcome="success",
                        duration_ms=round((time.monotonic() - started) * 1000, 3),
                    )
                if self._log_llm >= 2:
                    self._logger.info(
                        "llm.prompt",
                        operation=request.operation,
                        correlation_id=(
                            str(request.correlation_id) if request.correlation_id else None
                        ),
                        system_prompt=request.system_prompt,
                        user_prompt=request.user_prompt,
                    )
                    self._logger.info(
                        "llm.completion",
                        operation=request.operation,
                        correlation_id=(
                            str(request.correlation_id) if request.correlation_id else None
                        ),
                        payload=dict(result.payload),
                    )
                return result
        finally:
            self._bulkhead.release()

    def _delay(self, attempt: int, retry_after: float | None) -> float:
        if retry_after is not None:
            return min(max(retry_after, 0.0), self._max_delay)
        ceiling = min(self._base_delay * (2 ** (attempt - 1)), self._max_delay)
        return ceiling * self._rand()
