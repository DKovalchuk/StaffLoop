"""Deterministic decision explanations from a stored DecisionTrace.

The explanation states the facts and the policy version; it never promises an approval or a
payment and never invents legal prose. The localized headline is a key (T12 owns the
catalogs). This path never calls an LLM, so the offline demo has the same explanation.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from staffloop.application.ports.identity import ApplicationError

_FACT_KEYS = (
    "request.absence_type",
    "request.starts_on",
    "request.ends_on",
    "request.charged_amount",
    "balance.available_days",
    "coverage.ok",
    "coverage.shortfall",
)


@dataclass(frozen=True, slots=True)
class DecisionExplanation:
    trace_id: str
    policy_id: str
    policy_version: int
    reason_code: str
    headline_key: str
    facts: tuple[tuple[str, str], ...]
    trace_link: str | None
    replayable: bool = True


def explain_trace(payload: Mapping[str, Any]) -> DecisionExplanation:
    """Build a bounded, deterministic explanation from a trace payload."""
    try:
        trace_id = str(payload["trace_id"])
        policy_id = str(payload["policy_id"])
        policy_version = int(payload["policy_version"])
        reason_code = str(payload["reason_code"])
    except (KeyError, TypeError, ValueError) as error:
        raise ApplicationError("validation_failed", status=422) from error
    facts = _bounded_facts(payload.get("facts_snapshot"))
    request_id = payload.get("request_id")
    return DecisionExplanation(
        trace_id=trace_id,
        policy_id=policy_id,
        policy_version=policy_version,
        reason_code=reason_code,
        headline_key=f"policy.reason.{reason_code.lower()}",
        facts=facts,
        trace_link=(f"/api/v1/requests/{request_id}/trace" if request_id is not None else None),
    )


def _bounded_facts(raw: object) -> tuple[tuple[str, str], ...]:
    if not isinstance(raw, list):
        return ()
    values: dict[str, str] = {}
    for item in raw:
        if not isinstance(item, Mapping):
            continue
        key = item.get("id") or item.get("fact_id")
        if key not in _FACT_KEYS:
            continue
        value = item.get("value")
        values[str(key)] = _bounded_text(value)
    return tuple((key, values[key]) for key in _FACT_KEYS if key in values)


def _bounded_text(value: object) -> str:
    text = str(value)
    return text if len(text) <= 200 else text[:197] + "..."
