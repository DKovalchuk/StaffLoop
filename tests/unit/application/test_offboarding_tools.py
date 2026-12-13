"""Offboarding agent tool argument models and scope declarations."""

from __future__ import annotations

from uuid import uuid4

import pytest
from pydantic import ValidationError

from staffloop.application.agent_tools.offboarding_tools import (
    GetOffboardingStatusInput,
    GetOffboardingStatusTool,
)

pytestmark = pytest.mark.unit


def test_get_offboarding_status_requires_exactly_one_selector() -> None:
    with pytest.raises(ValidationError):
        GetOffboardingStatusInput.model_validate({})
    with pytest.raises(ValidationError):
        GetOffboardingStatusInput.model_validate(
            {"offboarding_case_id": str(uuid4()), "employee_id": str(uuid4())}
        )
    model = GetOffboardingStatusInput.model_validate({"employee_id": str(uuid4())})
    assert model.include_checklist is True


def test_get_offboarding_status_scope_groups_and_rate_limit_match_spec_12() -> None:
    assert GetOffboardingStatusTool.scope_groups == (
        frozenset({"employee"}),
        frozenset({"hr"}),
        frozenset({"director"}),
        frozenset({"task_owner"}),
    )
    assert GetOffboardingStatusTool.rate_limit == (60, 60)
    assert GetOffboardingStatusTool.two_phase is False
