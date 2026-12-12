"""Offer aggregate: sent terms, single-use acceptance token and terminal states.

The plaintext acceptance token is generated and delivered by the application layer; only its
SHA-256 is stored here. The offer is the human hire decision's record: it is created by an
explicit HR action, and acceptance is the only path to employee creation.
"""

from __future__ import annotations

import calendar
import re
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from typing import Any
from uuid import UUID

from staffloop.domain.hiring.events import json_safe
from staffloop.domain.people.contract import ContractTerm
from staffloop.domain.shared.entity import AggregateRoot
from staffloop.domain.shared.errors import InvalidTransition, InvariantViolation
from staffloop.domain.shared.events import DomainEvent
from staffloop.domain.shared.ids import new_id
from staffloop.domain.shared.value_objects import Fte, Money

_TOKEN_HASH = re.compile(r"^[0-9a-f]{64}$")
_MAX_PROBATION_MONTHS = Decimal("6")


class OfferStatus(StrEnum):
    DRAFT = "draft"
    SENT = "sent"
    ACCEPTED = "accepted"
    DECLINED = "declined"
    EXPIRED = "expired"


def add_months(value: date, months: int) -> date:
    """Calendar-month addition clamped to the last valid day of the target month."""
    total = value.month - 1 + months
    year = value.year + total // 12
    month = total % 12 + 1
    day = min(value.day, calendar.monthrange(year, month)[1])
    return date(year, month, day)


@dataclass(eq=False, kw_only=True)
class Offer(AggregateRoot[UUID]):
    """Offer letter terms and acceptance lifecycle."""

    organization_id: UUID
    candidate_id: UUID
    requisition_id: UUID
    offer_no: str
    org_unit_id: UUID
    term_type: ContractTerm
    fte: Fte
    salary: Money
    start_date: date
    expires_at: datetime
    created_by_user_id: UUID
    created_at: datetime
    updated_at: datetime
    status: OfferStatus = OfferStatus.DRAFT
    position_id: UUID | None = None
    work_schedule_id: UUID | None = None
    end_date: date | None = None
    probation_end_date: date | None = None
    sent_at: datetime | None = None
    responded_at: datetime | None = None
    acceptance_token_hash: str | None = None
    token_expires_at: datetime | None = None
    document_id: UUID | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.status, OfferStatus):
            raise InvariantViolation("offer.status.invalid")
        if not self.offer_no.strip():
            raise InvariantViolation("offer.number.required")
        if not isinstance(self.term_type, ContractTerm):
            raise InvariantViolation("offer.term_type.invalid")
        if self.expires_at.tzinfo is None or self.created_at.tzinfo is None:
            raise InvariantViolation("offer.instant.naive")
        if self.expires_at <= self.created_at:
            raise InvariantViolation("offer.expiry.not_after_creation")
        if self.probation_end_date is not None and self.probation_end_date < self.start_date:
            raise InvariantViolation("offer.probation.end_before_start")
        if self.term_type is ContractTerm.FIXED_TERM:
            if self.end_date is None:
                raise InvariantViolation("offer.fixed_term.end_date_required")
            if self.end_date <= self.start_date:
                raise InvariantViolation("offer.end_date.not_after_start")
        elif self.end_date is not None:
            raise InvariantViolation("offer.indefinite.end_date_forbidden")
        if self.work_schedule_id is None:
            raise InvariantViolation("offer.work_schedule.required")
        if self.status in {OfferStatus.ACCEPTED, OfferStatus.DECLINED} and (
            self.responded_at is None
        ):
            raise InvariantViolation("offer.responded_at.required")
        if self.status is OfferStatus.SENT and self.sent_at is None:
            raise InvariantViolation("offer.sent_at.required")
        if self.acceptance_token_hash is not None and not _TOKEN_HASH.match(
            self.acceptance_token_hash
        ):
            raise InvariantViolation("offer.token_hash.invalid")

    @classmethod
    def create(
        cls,
        *,
        offer_id: UUID,
        organization_id: UUID,
        candidate_id: UUID,
        requisition_id: UUID,
        offer_no: str,
        org_unit_id: UUID,
        term_type: ContractTerm,
        fte: Fte,
        salary: Money,
        start_date: date,
        probation_months: int,
        expires_at: datetime,
        created_by_user_id: UUID,
        now: datetime,
        work_schedule_id: UUID,
        end_date: date | None = None,
        position_id: UUID | None = None,
    ) -> Offer:
        if not isinstance(probation_months, int) or not 0 <= probation_months <= 6:
            raise InvariantViolation("offer.probation.out_of_range")
        probation_end = add_months(start_date, probation_months) if probation_months > 0 else None
        offer = cls(
            id=offer_id,
            organization_id=organization_id,
            candidate_id=candidate_id,
            requisition_id=requisition_id,
            offer_no=offer_no,
            position_id=position_id,
            work_schedule_id=work_schedule_id,
            org_unit_id=org_unit_id,
            end_date=end_date,
            term_type=term_type,
            fte=fte,
            salary=salary,
            start_date=start_date,
            probation_end_date=probation_end,
            expires_at=expires_at,
            created_by_user_id=created_by_user_id,
            created_at=now,
            updated_at=now,
            status=OfferStatus.DRAFT,
        )
        offer._record("offer.created", now, candidate_id=candidate_id, offer_no=offer_no)
        return offer

    def send(self, *, token_hash: str, now: datetime) -> None:
        if self.status is not OfferStatus.DRAFT:
            raise InvalidTransition("offer.send", details={"status": self.status.value})
        if not _TOKEN_HASH.match(token_hash):
            raise InvariantViolation("offer.token_hash.invalid")
        self.status = OfferStatus.SENT
        self.sent_at = now
        self.acceptance_token_hash = token_hash
        self.token_expires_at = self.expires_at
        self.updated_at = now
        self._record("offer.sent", now, offer_no=self.offer_no)

    def is_expired(self, *, now: datetime) -> bool:
        deadline = self.token_expires_at or self.expires_at
        return self.status is OfferStatus.SENT and now > deadline

    def expire(self, *, now: datetime) -> None:
        if self.status is not OfferStatus.SENT:
            raise InvalidTransition("offer.expire", details={"status": self.status.value})
        self.status = OfferStatus.EXPIRED
        self.responded_at = now
        self.updated_at = now
        self._record("offer.expired", now, offer_no=self.offer_no)

    def accept(self, *, now: datetime) -> None:
        if self.status is not OfferStatus.SENT:
            raise InvalidTransition("offer.accept", details={"status": self.status.value})
        if self.is_expired(now=now):
            raise InvalidTransition("offer.expired", details={"offer_no": self.offer_no})
        self.status = OfferStatus.ACCEPTED
        self.responded_at = now
        self.updated_at = now
        self._record("offer.accepted", now, offer_no=self.offer_no)

    def decline(self, *, now: datetime) -> None:
        if self.status is not OfferStatus.SENT:
            raise InvalidTransition("offer.decline", details={"status": self.status.value})
        self.status = OfferStatus.DECLINED
        self.responded_at = now
        self.updated_at = now
        self._record("offer.declined", now, offer_no=self.offer_no)

    def _record(self, event_type: str, now: datetime, **payload: Any) -> None:
        self.version += 1
        self.record(
            DomainEvent(
                event_id=new_id(),
                event_type=event_type,
                event_version=1,
                occurred_at=now,
                aggregate_type="offer",
                aggregate_id=self.id,
                aggregate_version=self.version,
                actor_type="system",
                payload=json_safe(dict(payload)),
            )
        )

    @classmethod
    def reconstitute(cls, **values: Any) -> Offer:
        return cls(**values)
