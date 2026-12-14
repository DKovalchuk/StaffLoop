"""`accept_offer` input, principal binding and rate limit (SPEC/12)."""

from __future__ import annotations

from uuid import uuid4

import pytest
from pydantic import ValidationError

from staffloop.application.agent_tools.contracts import ToolPrincipal
from staffloop.application.agent_tools.hiring_tools import AcceptOfferInput, AcceptOfferTool

pytestmark = pytest.mark.unit

BASE = {
    "offer_token": "t" * 40,
    "full_name": "Alexandru Ursu",
    "consent": True,
    "locale": "ro",
}


def test_accept_offer_input_contract() -> None:
    assert AcceptOfferInput.model_validate(BASE).locale == "ro"
    with pytest.raises(ValidationError):
        AcceptOfferInput.model_validate({**BASE, "consent": False})
    with pytest.raises(ValidationError):
        AcceptOfferInput.model_validate({**BASE, "offer_token": "short"})
    with pytest.raises(ValidationError):
        AcceptOfferInput.model_validate({**BASE, "full_name": ""})
    with pytest.raises(ValidationError):
        AcceptOfferInput.model_validate({**BASE, "locale": "de"})
    with pytest.raises(ValidationError):
        AcceptOfferInput.model_validate({**BASE, "extra": True})


def test_accept_offer_principal_binding_and_rate_limit() -> None:
    assert AcceptOfferTool.principal_binding == "offer_token"
    assert AcceptOfferTool.scope_groups == (frozenset({"candidate_token"}),)
    assert AcceptOfferTool.rate_limit == (10, 60)
    assert AcceptOfferTool.two_phase is True


def test_offer_principal_idempotency_identity() -> None:
    offer_id = uuid4()
    candidate_id = uuid4()
    principal = ToolPrincipal.from_offer(
        organization_id=uuid4(),
        offer_id=offer_id,
        offer_token_hash="a" * 64,
        candidate_id=candidate_id,
    )
    assert principal.idempotency_principal_id == candidate_id
    assert principal.idempotency_scope == f"offer:{offer_id}"
    assert principal.scopes == frozenset({"candidate_token"})
