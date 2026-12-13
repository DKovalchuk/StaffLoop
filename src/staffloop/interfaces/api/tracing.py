"""Request correlation for the agent gateway (full rollout in SPEC/20 / T23–T25)."""

from __future__ import annotations

from uuid import NAMESPACE_URL, UUID, uuid5

from fastapi import Request

from staffloop.application.ports.identity import ApplicationError

CORRELATION_HEADER = "X-Correlation-ID"


def request_correlation_id(request: Request) -> UUID:
    """Accept a UUID correlation id or derive one from the request id."""
    raw = request.headers.get(CORRELATION_HEADER)
    if raw is None:
        return uuid5(
            NAMESPACE_URL,
            f"staffloop:correlation:{getattr(request.state, 'request_id', '')}",
        )
    try:
        return UUID(raw)
    except (ValueError, AttributeError) as error:
        raise ApplicationError("validation_failed", status=422) from error
