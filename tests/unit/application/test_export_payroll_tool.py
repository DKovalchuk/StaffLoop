"""`export_payroll` input and scope declarations (SPEC/12)."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from staffloop.application.agent_tools.export_payroll import (
    ExportPayrollInput,
    ExportPayrollTool,
)

pytestmark = pytest.mark.unit


def test_export_payroll_period_and_kind_are_strict() -> None:
    with pytest.raises(ValidationError):
        ExportPayrollInput.model_validate({"period": "2026-13", "export": "pontaj"})
    with pytest.raises(ValidationError):
        ExportPayrollInput.model_validate({"period": "2026-3", "export": "pontaj"})
    with pytest.raises(ValidationError):
        ExportPayrollInput.model_validate({"period": "2026-03", "export": "pdf"})
    with pytest.raises(ValidationError):
        ExportPayrollInput.model_validate(
            {"period": "2026-03", "export": "borderou", "diagnosis": "secret"}
        )
    model = ExportPayrollInput.model_validate(
        {"period": "2026-03", "export": "borderou", "include_zero_rows": True}
    )
    assert model.format == "csv"


def test_export_payroll_scope_rate_and_phase_match_spec_12() -> None:
    assert ExportPayrollTool.scope_groups == (frozenset({"accountant"}),)
    assert ExportPayrollTool.rate_limit == (10, 3600)
    assert ExportPayrollTool.two_phase is False
