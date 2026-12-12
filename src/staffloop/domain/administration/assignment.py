"""Scoped, time-bounded role assignment.

The assignment, not the role, owns the scope and validity window. Expired or revoked
assignments are inert; they remain rows for audit and history.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from uuid import UUID

from staffloop.domain.shared.entity import AggregateRoot
from staffloop.domain.shared.errors import InvariantViolation


class AssignmentScope(StrEnum):
    SELF = "self"
    ORG_UNIT = "org_unit"
    COMPANY = "company"


@dataclass(eq=False, kw_only=True)
class UserRoleAssignment(AggregateRoot[UUID]):
    """One user-to-role grant with scope and validity."""

    user_id: UUID
    role_id: UUID
    scope_type: AssignmentScope
    valid_from: datetime
    valid_to: datetime | None = None
    scope_id: UUID | None = None
    granted_by_user_id: UUID | None = None
    reason: str | None = None

    def __post_init__(self) -> None:
        if self.valid_from.tzinfo is None:
            raise InvariantViolation("assignment.valid_from.naive")
        if self.valid_to is not None:
            if self.valid_to.tzinfo is None:
                raise InvariantViolation("assignment.valid_to.naive")
            if self.valid_to <= self.valid_from:
                raise InvariantViolation("assignment.window.invalid")
        if self.scope_type is AssignmentScope.ORG_UNIT:
            if self.scope_id is None:
                raise InvariantViolation("assignment.scope_id.required")
        elif self.scope_id is not None:
            raise InvariantViolation("assignment.scope_id.unexpected")

    @classmethod
    def grant(
        cls,
        *,
        assignment_id: UUID,
        user_id: UUID,
        role_id: UUID,
        scope_type: AssignmentScope,
        valid_from: datetime,
        valid_to: datetime | None = None,
        scope_id: UUID | None = None,
        granted_by_user_id: UUID | None = None,
        reason: str | None = None,
    ) -> UserRoleAssignment:
        """Create an assignment after validating its window and scope."""
        return cls(
            id=assignment_id,
            user_id=user_id,
            role_id=role_id,
            scope_type=scope_type,
            valid_from=valid_from,
            valid_to=valid_to,
            scope_id=scope_id,
            granted_by_user_id=granted_by_user_id,
            reason=reason,
        )

    def is_active_at(self, now: datetime) -> bool:
        """True inside the half-open window ``[valid_from, valid_to)``."""
        self._require_aware(now)
        if now < self.valid_from:
            return False
        return self.valid_to is None or now < self.valid_to

    def revoke(self, *, at: datetime) -> None:
        """Close the window at ``at``; a second revoke keeps the first instant."""
        self._require_aware(at)
        if at <= self.valid_from:
            raise InvariantViolation("assignment.revoke.before_start")
        if self.valid_to is not None and self.valid_to <= at:
            return
        self.valid_to = at
        self.version += 1

    def _require_aware(self, instant: datetime) -> None:
        if instant.tzinfo is None:
            raise InvariantViolation("assignment.instant.naive")

    @classmethod
    def reconstitute(cls, **values: object) -> UserRoleAssignment:
        """Rebuild from persistence without emitting events."""
        return cls(**values)  # type: ignore[arg-type]
