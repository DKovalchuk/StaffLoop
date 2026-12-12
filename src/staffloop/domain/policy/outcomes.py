"""Declared policy outcomes and their canonical request status mapping.

SPEC/15_POLICY_ENGINE.md section 6.1 fixes the seven outcomes. The mapping is data-shaped and
lives in code because it is part of the engine contract, not of a policy version.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from types import MappingProxyType
from typing import Final


class Outcome(StrEnum):
    AUTO_APPROVE = "auto_approve"
    REQUIRE_MANAGER = "require_manager"
    REQUIRE_DIRECTOR = "require_director"
    REQUIRE_OWNER = "require_owner"
    NEEDS_DOCUMENTS = "needs_documents"
    RECORD_ONLY = "record_only"
    REJECT = "reject"


class RequestStatus(StrEnum):
    """Canonical request statuses a policy outcome can produce."""

    AUTO_APPROVED = "auto_approved"
    PENDING_MANAGER = "pending_manager"
    PENDING_DIRECTOR = "pending_director"
    NEEDS_DOC = "needs_doc"
    RECORDED = "recorded"
    REJECTED = "rejected"


@dataclass(frozen=True, slots=True)
class OutcomeMapping:
    request_status: RequestStatus
    required_role: str
    auto_materialize: bool
    veto_eligible: bool


OUTCOME_MAP: Final = MappingProxyType(
    {
        Outcome.AUTO_APPROVE: OutcomeMapping(
            request_status=RequestStatus.AUTO_APPROVED,
            required_role="none",
            auto_materialize=True,
            veto_eligible=True,
        ),
        Outcome.REQUIRE_MANAGER: OutcomeMapping(
            request_status=RequestStatus.PENDING_MANAGER,
            required_role="manager",
            auto_materialize=False,
            veto_eligible=False,
        ),
        Outcome.REQUIRE_DIRECTOR: OutcomeMapping(
            request_status=RequestStatus.PENDING_DIRECTOR,
            required_role="director",
            auto_materialize=False,
            veto_eligible=False,
        ),
        Outcome.REQUIRE_OWNER: OutcomeMapping(
            request_status=RequestStatus.PENDING_DIRECTOR,
            required_role="owner",
            auto_materialize=False,
            veto_eligible=False,
        ),
        Outcome.NEEDS_DOCUMENTS: OutcomeMapping(
            request_status=RequestStatus.NEEDS_DOC,
            required_role="none",
            auto_materialize=False,
            veto_eligible=False,
        ),
        Outcome.RECORD_ONLY: OutcomeMapping(
            request_status=RequestStatus.RECORDED,
            required_role="none",
            auto_materialize=True,
            veto_eligible=False,
        ),
        Outcome.REJECT: OutcomeMapping(
            request_status=RequestStatus.REJECTED,
            required_role="none",
            auto_materialize=False,
            veto_eligible=False,
        ),
    }
)
