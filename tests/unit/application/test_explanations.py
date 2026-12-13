"""Deterministic decision explanations: facts, policy version and no free legal prose."""

from __future__ import annotations

from uuid import uuid4

import pytest

from staffloop.application.ai.explanations import explain_trace
from staffloop.application.ports.identity import ApplicationError

pytestmark = pytest.mark.unit


def payload() -> dict[str, object]:
    return {
        "trace_id": str(uuid4()),
        "request_id": str(uuid4()),
        "policy_id": "leave_approval",
        "policy_version": 1,
        "reason_code": "AUTO_APPROVED",
        "facts_snapshot": [
            {"id": "request.absence_type", "value": "annual"},
            {"id": "request.starts_on", "value": "2026-08-10"},
            {"id": "request.ends_on", "value": "2026-08-12"},
            {"id": "request.charged_amount", "value": "3"},
            {"id": "employee.national_id", "value": "should-not-appear"},
        ],
    }


def test_explanation_uses_facts_and_a_stable_key() -> None:
    explanation = explain_trace(payload())
    assert explanation.headline_key == "policy.reason.auto_approved"
    assert ("request.absence_type", "annual") in explanation.facts
    assert all("national_id" not in key for key, _ in explanation.facts)
    assert explanation.trace_link is not None
    assert explanation.replayable is True


def test_missing_required_fields_are_rejected() -> None:
    with pytest.raises(ApplicationError):
        explain_trace({"policy_id": "leave_approval"})
