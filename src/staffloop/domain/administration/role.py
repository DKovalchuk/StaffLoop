"""Role configuration aggregate.

Permissions are a code-seeded catalogue. A role is configuration data: administrators map
permissions to roles, but cannot invent a permission that no code path checks. System roles
are protected from deletion; every change emits ``role.updated`` so caches invalidate.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from uuid import UUID

from staffloop.domain.administration.catalogue import PERMISSION_CODES
from staffloop.domain.shared.entity import AggregateRoot
from staffloop.domain.shared.errors import InvariantViolation
from staffloop.domain.shared.events import DomainEvent
from staffloop.domain.shared.ids import new_id

_ROLE_CODE = re.compile(r"^[a-z][a-z0-9_]*$")
_PERMISSION_CODE = re.compile(r"^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)+$")


class RoleScopeKind(StrEnum):
    SELF = "self"
    ORG_UNIT_SUBTREE = "org_unit_subtree"
    COMPANY = "company"
    FINANCE = "finance"
    ASSIGNMENT = "assignment"


@dataclass(frozen=True, slots=True, kw_only=True)
class Permission:
    """One capability checked by code; the table mirrors this catalogue."""

    code: str
    resource: str
    action: str
    is_system: bool = True

    def __post_init__(self) -> None:
        if not _PERMISSION_CODE.match(self.code):
            raise InvariantViolation("permission.code.invalid", details={"code": self.code})
        if not self.resource or not self.action:
            raise InvariantViolation("permission.parts.empty")
        expected_resource, _, expected_action = self.code.partition(".")
        if self.resource != expected_resource or self.action != expected_action:
            raise InvariantViolation(
                "permission.parts.mismatch",
                details={"code": self.code, "resource": self.resource, "action": self.action},
            )

    @classmethod
    def from_code(cls, code: str) -> Permission:
        resource, _, action = code.partition(".")
        return cls(code=code, resource=resource, action=action)


@dataclass(eq=False, kw_only=True)
class Role(AggregateRoot[UUID]):
    """Configurable role with a baseline permission set."""

    organization_id: UUID
    code: str
    scope_kind: RoleScopeKind
    rank: int
    is_system: bool
    permission_codes: frozenset[str] = field(default_factory=frozenset)

    def __post_init__(self) -> None:
        if not _ROLE_CODE.match(self.code):
            raise InvariantViolation("role.code.invalid", details={"code": self.code})
        if self.rank < 0:
            raise InvariantViolation("role.rank.negative")
        for code in self.permission_codes:
            if not _PERMISSION_CODE.match(code):
                raise InvariantViolation("permission.code.invalid", details={"code": code})
            if code not in PERMISSION_CODES:
                raise InvariantViolation("permission.unknown", details={"code": code})

    @classmethod
    def create(
        cls,
        *,
        role_id: UUID,
        organization_id: UUID,
        code: str,
        scope_kind: RoleScopeKind,
        rank: int,
        is_system: bool,
        permission_codes: set[str] | frozenset[str] | None = None,
        now: datetime | None = None,
    ) -> Role:
        """Create a role; ``now`` is accepted for a uniform factory signature."""
        del now  # creation is audited by the caller, not a role.updated event
        return cls(
            id=role_id,
            organization_id=organization_id,
            code=code,
            scope_kind=scope_kind,
            rank=rank,
            is_system=is_system,
            permission_codes=frozenset(permission_codes or ()),
        )

    def grant_permission(self, code: str, *, now: datetime) -> bool:
        """Grant a catalogue permission; returns False when already present."""
        self._require_aware(now)
        if not _PERMISSION_CODE.match(code):
            raise InvariantViolation("permission.code.invalid", details={"code": code})
        if code not in PERMISSION_CODES:
            raise InvariantViolation("permission.unknown", details={"code": code})
        if code in self.permission_codes:
            return False
        self.permission_codes = frozenset((*self.permission_codes, code))
        self._record_updated(now, permission_code=code, operation="granted")
        return True

    def revoke_permission(self, code: str, *, now: datetime) -> bool:
        """Revoke a catalogue permission; returns False when it was not granted."""
        self._require_aware(now)
        if code not in self.permission_codes:
            return False
        self.permission_codes = frozenset(item for item in self.permission_codes if item != code)
        self._record_updated(now, permission_code=code, operation="revoked")
        return True

    def assert_deletable(self) -> None:
        """System roles are protected from deletion."""
        if self.is_system:
            raise InvariantViolation("role.system.protected", details={"code": self.code})

    def _require_aware(self, now: datetime) -> None:
        if now.tzinfo is None:
            raise InvariantViolation("role.updated_at.naive")

    def _record_updated(self, now: datetime, **payload: object) -> None:
        self._require_aware(now)
        self.version += 1
        self.record(
            DomainEvent(
                event_id=new_id(),
                event_type="role.updated",
                event_version=1,
                occurred_at=now,
                aggregate_type="role",
                aggregate_id=self.id,
                aggregate_version=self.version,
                actor_type="system",
                payload=dict(payload),
            )
        )

    @classmethod
    def reconstitute(cls, **values: object) -> Role:
        """Rebuild from persistence without emitting events."""
        return cls(**values)  # type: ignore[arg-type]
