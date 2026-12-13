"""Shared plumbing for hiring use cases: authorization, audit, events, tokens, idempotency.

The use cases are the application boundary of AC-01. They own the transaction, the audit
trail, the domain-event write and the idempotency guard; the aggregates own the invariants.
"""

from __future__ import annotations

import hashlib
import secrets
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any
from uuid import UUID

from staffloop.application.ports.hiring import TokenFactory
from staffloop.application.ports.identity import (
    AccessProfile,
    ApplicationError,
    AuthenticationFailed,
    UnitOfWork,
    UnitOfWorkFactory,
)
from staffloop.core.clock import Clock
from staffloop.domain.identity_access.access import (
    AccessScope,
    AuthorizationDenied,
    assert_permission,
)
from staffloop.domain.platform.audit import AuditRecord
from staffloop.domain.shared.entity import AggregateRoot

IDEMPOTENCY_TTL = timedelta(hours=24)
HR_DELEGATION_SCOPES = frozenset({"all", "hiring"})


@dataclass(frozen=True, slots=True)
class HiringMutation:
    """A completed hiring mutation; ``token`` is delivered out of band, never in the body."""

    body: dict[str, Any] = field(default_factory=dict)
    status_code: int = 201
    replayed: bool = False
    token: str | None = None


class RandomTokenFactory(TokenFactory):
    """Opaque single-use token; only its SHA-256 is stored (SPEC/02 Offer)."""

    def issue(self) -> tuple[str, str]:
        token = secrets.token_urlsafe(32)
        return token, hashlib.sha256(token.encode("utf-8")).hexdigest()


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


class HiringUseCase:
    """Base class: clock, actor resolution, role/ABAC check, audit and event helpers."""

    def __init__(self, uow_factory: UnitOfWorkFactory, *, clock: Clock) -> None:
        self._uow_factory = uow_factory
        self._clock = clock

    def _now(self) -> datetime:
        return self._clock.now()

    @staticmethod
    def _ttl() -> timedelta:
        return IDEMPOTENCY_TTL

    def _profile(self, uow: UnitOfWork, user_id: UUID) -> AccessProfile:
        profile = uow.directory.load_profile(user_id, now=self._now())
        if profile is None:
            raise AuthenticationFailed("authentication_required")
        if not profile.is_active:
            raise AuthenticationFailed("user_disabled", status=403)
        return profile

    def _require_hr(
        self,
        uow: UnitOfWork,
        *,
        user_id: UUID,
        permission: str,
        now: datetime,
        request_id: str | None,
        audit_denial: bool = True,
    ) -> AccessProfile:
        """RBAC + ``hr_company_wide_or_active_hr_delegation`` ABAC.

        The route matrix allows HR company-wide and a director only through an active HR
        delegation; the permission alone does not widen the scope (SPEC/13 §6.3, row 14-19).
        """
        profile = self._profile(uow, user_id)
        grant = profile.grant()
        try:
            assert_permission(grant, permission, scope_type=AccessScope.COMPANY)
            if "hr" not in profile.role_codes:
                delegated = any(
                    item.scope in HR_DELEGATION_SCOPES and permission in item.permissions
                    for item in profile.delegated_grants
                )
                if not delegated:
                    raise AuthorizationDenied(
                        "forbidden",
                        details={"abac": "hr_company_wide_or_active_hr_delegation"},
                    )
        except AuthorizationDenied as denied:
            if audit_denial:
                uow.audit.append(
                    AuditRecord(
                        organization_id=profile.organization_id,
                        action="hiring.authorize",
                        entity_type="permission",
                        actor_type="user",
                        actor_user_id=profile.user_id,
                        actor_role=profile.primary_role_code,
                        occurred_at=now,
                        outcome="denied",
                        error_code=denied.code,
                        request_id=request_id,
                        after_state={"permission": permission},
                    )
                )
                uow.commit()
            raise
        return profile

    def _audit(
        self,
        uow: UnitOfWork,
        *,
        profile: AccessProfile,
        now: datetime,
        action: str,
        entity_type: str,
        entity_id: UUID | None,
        after_state: Mapping[str, Any] | None = None,
        request_id: str | None = None,
        actor_type: str = "user",
    ) -> None:
        uow.audit.append(
            AuditRecord(
                organization_id=profile.organization_id,
                action=action,
                entity_type=entity_type,
                actor_type=actor_type,  # type: ignore[arg-type]
                actor_user_id=profile.user_id,
                actor_role=profile.primary_role_code,
                occurred_at=now,
                entity_id=entity_id,
                after_state=dict(after_state) if after_state else None,
                outcome="success",
                request_id=request_id,
            )
        )

    def _audit_system(
        self,
        uow: UnitOfWork,
        *,
        organization_id: UUID,
        now: datetime,
        action: str,
        entity_type: str,
        entity_id: UUID | None,
        after_state: Mapping[str, Any] | None = None,
        request_id: str | None = None,
    ) -> None:
        uow.audit.append(
            AuditRecord(
                organization_id=organization_id,
                action=action,
                entity_type=entity_type,
                actor_type="system",
                occurred_at=now,
                entity_id=entity_id,
                after_state=dict(after_state) if after_state else None,
                outcome="success",
                request_id=request_id,
            )
        )

    def _publish(
        self, uow: UnitOfWork, aggregate: AggregateRoot[Any], *, organization_id: UUID
    ) -> None:
        for event in aggregate.pull_events():
            uow.events.append(event, organization_id=organization_id)

    def _audit_denial(
        self,
        uow: UnitOfWork,
        *,
        organization_id: UUID,
        user_id: UUID | None,
        now: datetime,
        action: str,
        denied: Exception,
        request_id: str | None,
        entity_type: str = "candidate",
        entity_id: UUID | None = None,
    ) -> None:
        uow.audit.append(
            AuditRecord(
                organization_id=organization_id,
                action=action,
                entity_type=entity_type,
                actor_type="user" if user_id else "system",
                actor_user_id=user_id,
                occurred_at=now,
                entity_id=entity_id,
                outcome="denied",
                error_code=getattr(denied, "code", "forbidden"),
                request_id=request_id,
            )
        )
        uow.commit()

    def _replay(self, record: Any) -> dict[str, Any]:
        return dict(record.response_body or {})


def hr_allowed(profile: AccessProfile, permission: str) -> bool:
    """Pure ``hr_company_wide_or_active_hr_delegation`` predicate (no audit side effect)."""
    if permission not in profile.permissions:
        return False
    if "hr" in profile.role_codes:
        return True
    return any(
        item.scope in HR_DELEGATION_SCOPES and permission in item.permissions
        for item in profile.delegated_grants
    )


def require_actor_employee(profile: AccessProfile) -> UUID:
    if profile.employee_id is None:
        raise AuthenticationFailed("forbidden", status=403)
    return profile.employee_id


def not_found(code: str = "not_found") -> ApplicationError:
    return ApplicationError(code, status=404)
