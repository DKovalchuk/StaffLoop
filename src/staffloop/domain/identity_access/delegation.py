"""Delegation of business authority from one user to another.

A delegation is a business authority grant, not an agent-token scope. It is valid only
inside its half-open window, only while it is active and not revoked, and only for an
active delegate. A disabled delegator does not invalidate an existing rule: this is the
AC-06 anchor (HR is disabled, the HR-to-director delegation stays valid).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from uuid import UUID

from staffloop.domain.shared.entity import AggregateRoot
from staffloop.domain.shared.errors import InvariantViolation
from staffloop.domain.shared.events import DomainEvent
from staffloop.domain.shared.ids import new_id


class DelegationScope(StrEnum):
    """Business scope vocabulary from SPEC/13_RBAC_MATRIX.md §8."""

    ALL = "all"
    LEAVE = "leave"
    SICK = "sick"
    HIRING = "hiring"
    OFFBOARDING = "offboarding"
    DOCUMENTS = "documents"
    POLICIES = "policies"


class DelegationReason(StrEnum):
    """Canonical reason vocabulary from SPEC/13_RBAC_MATRIX.md §8."""

    MATERNITY_LEAVE = "maternity_leave"
    PARENTAL_LEAVE = "parental_leave"
    VACATION = "vacation"
    SICK_LEAVE = "sick_leave"
    BUSINESS_TRIP = "business_trip"
    OTHER = "other"


@dataclass(eq=False, kw_only=True)
class DelegationRule(AggregateRoot[UUID]):
    """One time-bounded delegation grant."""

    organization_id: UUID
    delegator_user_id: UUID
    delegate_user_id: UUID
    scope: DelegationScope
    reason_code: DelegationReason
    starts_at: datetime
    ends_at: datetime
    is_active: bool
    created_by_user_id: UUID
    reason: str | None = None
    revoked_at: datetime | None = None

    def __post_init__(self) -> None:
        if self.delegator_user_id == self.delegate_user_id:
            raise InvariantViolation("delegation.users.same")
        if not isinstance(self.scope, DelegationScope):
            raise InvariantViolation("delegation.scope.invalid", details={"scope": str(self.scope)})
        if not isinstance(self.reason_code, DelegationReason):
            raise InvariantViolation(
                "delegation.reason.invalid", details={"reason": str(self.reason_code)}
            )
        if self.starts_at.tzinfo is None:
            raise InvariantViolation("delegation.starts_at.naive")
        if self.ends_at.tzinfo is None:
            raise InvariantViolation("delegation.ends_at.naive")
        if self.ends_at <= self.starts_at:
            raise InvariantViolation("delegation.window.invalid")
        if self.revoked_at is not None:
            if self.revoked_at.tzinfo is None:
                raise InvariantViolation("delegation.revoked_at.naive")
            if self.revoked_at < self.starts_at:
                raise InvariantViolation("delegation.revoked_at.before_start")

    @classmethod
    def create(
        cls,
        *,
        delegation_id: UUID,
        organization_id: UUID,
        delegator_user_id: UUID,
        delegate_user_id: UUID,
        scope: DelegationScope,
        reason_code: DelegationReason,
        starts_at: datetime,
        ends_at: datetime,
        created_by_user_id: UUID,
        now: datetime,
        reason: str | None = None,
    ) -> DelegationRule:
        """Create an active delegation and record ``delegation.created``."""
        cls._require_aware(now, "delegation.now.naive")
        rule = cls(
            id=delegation_id,
            organization_id=organization_id,
            delegator_user_id=delegator_user_id,
            delegate_user_id=delegate_user_id,
            scope=scope,
            reason_code=reason_code,
            starts_at=starts_at,
            ends_at=ends_at,
            is_active=True,
            created_by_user_id=created_by_user_id,
            reason=reason,
        )
        rule._record(
            "delegation.created",
            now,
            scope=scope.value,
            reason_code=reason_code.value,
            starts_at=starts_at.isoformat(),
            ends_at=ends_at.isoformat(),
        )
        return rule

    def is_valid_at(self, now: datetime, *, delegate_active: bool) -> bool:
        """True only inside the window, when active, unrevoked, and the delegate is active."""
        self._require_aware(now, "delegation.now.naive")
        if not self.is_active or self.revoked_at is not None:
            return False
        if not delegate_active:
            return False
        return self.starts_at <= now < self.ends_at

    def revoke(self, *, at: datetime) -> None:
        """Close the delegation; repeated revocation keeps the first instant and one event."""
        self._require_aware(at, "delegation.revoked_at.naive")
        if at < self.starts_at:
            raise InvariantViolation("delegation.revoke.before_start")
        if self.revoked_at is not None:
            return
        self.revoked_at = at
        self._record("delegation.revoked", at)

    def _record(self, event_type: str, now: datetime, **payload: object) -> None:
        self.version += 1
        self.record(
            DomainEvent(
                event_id=new_id(),
                event_type=event_type,
                event_version=1,
                occurred_at=now,
                aggregate_type="delegation_rule",
                aggregate_id=self.id,
                aggregate_version=self.version,
                actor_type="system",
                payload={
                    "delegator_user_id": str(self.delegator_user_id),
                    "delegate_user_id": str(self.delegate_user_id),
                    **payload,
                },
            )
        )

    @staticmethod
    def _require_aware(instant: datetime, code: str) -> None:
        if instant.tzinfo is None:
            raise InvariantViolation(code)

    @classmethod
    def reconstitute(cls, **values: object) -> DelegationRule:
        """Rebuild from persistence without emitting events."""
        return cls(**values)  # type: ignore[arg-type]
