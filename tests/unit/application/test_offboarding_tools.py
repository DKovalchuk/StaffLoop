"""Offboarding agent tool argument models and scope declarations."""

from __future__ import annotations

from uuid import uuid4

import pytest
from pydantic import ValidationError

from staffloop.application.agent_tools.offboarding_tools import (
    CompleteTaskInput,
    CompleteTaskTool,
    GetOffboardingStatusInput,
    GetOffboardingStatusTool,
    InitiateResignationInput,
    InitiateResignationTool,
)

pytestmark = pytest.mark.unit


def test_initiate_resignation_rejects_unknown_fields_and_inverted_dates() -> None:
    with pytest.raises(ValidationError):
        InitiateResignationInput.model_validate(
            {
                "resignation_date": "2026-06-15",
                "ground": "standard",
                "termination_date": "2026-06-30",
            }
        )
    with pytest.raises(ValidationError):
        InitiateResignationInput.model_validate(
            {
                "resignation_date": "2026-06-15",
                "ground": "standard",
                "requested_last_working_day": "2026-06-14",
            }
        )


def test_initiate_resignation_accepts_the_spec_schema() -> None:
    model = InitiateResignationInput.model_validate(
        {
            "resignation_date": "2026-06-15",
            "ground": "art_85_2",
            "reason": "Relocation",
            "locale": "ro",
        }
    )
    assert model.ground == "art_85_2"
    assert model.locale == "ro"
    assert model.employee_id is None


def test_complete_task_evidence_shape_is_enforced() -> None:
    base = {
        "offboarding_case_id": str(uuid4()),
        "task_id": str(uuid4()),
        "expected_version": 0,
    }
    with pytest.raises(ValidationError):
        CompleteTaskInput.model_validate({**base, "evidence": {"kind": "note"}})
    with pytest.raises(ValidationError):
        CompleteTaskInput.model_validate({**base, "evidence": {"kind": "document"}})
    with pytest.raises(ValidationError):
        CompleteTaskInput.model_validate(
            {**base, "evidence": {"kind": "note", "note": "done", "extra": True}}
        )
    accepted = CompleteTaskInput.model_validate({**base, "evidence": {"kind": "signature"}})
    assert accepted.evidence.document_id is None


def test_get_offboarding_status_requires_exactly_one_selector() -> None:
    with pytest.raises(ValidationError):
        GetOffboardingStatusInput.model_validate({})
    with pytest.raises(ValidationError):
        GetOffboardingStatusInput.model_validate(
            {"offboarding_case_id": str(uuid4()), "employee_id": str(uuid4())}
        )
    model = GetOffboardingStatusInput.model_validate({"employee_id": str(uuid4())})
    assert model.include_checklist is True


def test_offboarding_tool_scopes_and_rate_limits_match_spec_12() -> None:
    assert InitiateResignationTool.scope_groups == (frozenset({"employee"}),)
    assert CompleteTaskTool.scope_groups == (frozenset({"task_owner"}),)
    assert GetOffboardingStatusTool.scope_groups == (
        frozenset({"employee"}),
        frozenset({"hr"}),
        frozenset({"director"}),
        frozenset({"task_owner"}),
    )
    assert InitiateResignationTool.rate_limit == (10, 60)
    assert CompleteTaskTool.rate_limit == (60, 60)
    assert GetOffboardingStatusTool.rate_limit == (60, 60)
    assert InitiateResignationTool.two_phase is True
    assert CompleteTaskTool.two_phase is True
    assert GetOffboardingStatusTool.two_phase is False
