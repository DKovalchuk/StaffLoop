"""`make_offer` input and scope declarations (SPEC/12)."""

from __future__ import annotations

from uuid import uuid4

import pytest
from pydantic import ValidationError

from staffloop.application.agent_tools.hiring_tools import MakeOfferInput, MakeOfferTool

pytestmark = pytest.mark.unit

BASE = {
    "candidate_id": str(uuid4()),
    "requisition_id": str(uuid4()),
    "position_id": str(uuid4()),
    "start_date": "2026-07-06",
    "salary": {"amount": "15000.00", "currency": "MDL"},
    "probation_months": 3,
    "work_schedule_id": str(uuid4()),
    "end_date": "2027-01-06",
    "expires_at": "2026-07-01T17:00:00+03:00",
    "locale": "ro",
}


def test_make_offer_requires_send_true_and_valid_terms() -> None:
    with pytest.raises(ValidationError):
        MakeOfferInput.model_validate({**BASE, "send": False})
    with pytest.raises(ValidationError):
        MakeOfferInput.model_validate({**BASE, "probation_months": 7})
    with pytest.raises(ValidationError):
        MakeOfferInput.model_validate({**BASE, "salary": {"amount": "15000", "currency": "EUR"}})
    with pytest.raises(ValidationError):
        MakeOfferInput.model_validate({**BASE, "expires_at": "2026-07-01T17:00:00"})
    with pytest.raises(ValidationError):
        MakeOfferInput.model_validate({**BASE, "end_date": "2026-07-06"})
    model = MakeOfferInput.model_validate(BASE)
    assert model.locale == "ro"
    assert model.send is True


def test_make_offer_scope_rate_and_phase_match_spec_12() -> None:
    assert MakeOfferTool.scope_groups == (frozenset({"hr"}),)
    assert MakeOfferTool.rate_limit == (20, 60)
    assert MakeOfferTool.two_phase is True
