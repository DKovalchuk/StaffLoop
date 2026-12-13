"""Shared plumbing for offboarding use cases (T09, AC-05/AC-06)."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

from staffloop.application.offboarding.ports import (
    OffboardingMutation,
    OffboardingUnitOfWork,
    OffboardingUnitOfWorkFactory,
)
from staffloop.application.ports.identity import (
    AccessProfile,
    ApplicationError,
    AuthenticationFailed,
)
from staffloop.core.clock import Clock
from staffloop.domain.offboarding.enums import OffboardingReason, PositionKind
from staffloop.domain.people.employee import TerminationReason
from staffloop.domain.platform.audit import AuditRecord
from staffloop.domain.shared.entity import AggregateRoot

IDEMPOTENCY_TTL = timedelta(hours=24)
OFFBOARDING_ROLES = frozenset({"employee", "manager", "director", "hr", "accountant"})
TASK_ROLES = frozenset({"employee", "hr", "manager", "director", "accountant"})
HR_DELEGATION_SCOPES = frozenset({"all", "offboarding"})
PENDING_REQUEST_STATUSES = (
    "submitted",
    "pending_manager",
    "pending_director",
    "needs_doc",
    "approved",
)


class OffboardingUseCase:
    """Base class: clock, actor resolution, authorization, audit, events and idempotency."""

    def __init__(self, uow_factory: OffboardingUnitOfWorkFactory, *, clock: Clock) -> None:
        self._uow_factory = uow_factory
        self._clock = clock

    def _now(self) -> datetime:
        return self._clock.now()

    @staticmethod
    def _ttl() -> timedelta:
        return IDEMPOTENCY_TTL

    def _profile(self, uow: OffboardingUnitOfWork, user_id: UUID) -> AccessProfile:
        profile = uow.directory.load_profile(user_id, now=self._now())
        if profile is None:
            raise AuthenticationFailed("authentication_required")
        if not profile.is_active:
            raise AuthenticationFailed("user_disabled", status=403)
        return profile

    @staticmethod
    def _require_roles(profile: AccessProfile, allowed: frozenset[str]) -> None:
        if not set(profile.role_codes) & allowed:
            raise AuthenticationFailed("forbidden", status=403)

    @staticmethod
    def _self_employee(profile: AccessProfile) -> UUID:
        if profile.employee_id is None:
            raise AuthenticationFailed("forbidden", status=403)
        return profile.employee_id

    @staticmethod
    def _require_hr_access(profile: AccessProfile, permission: str) -> None:
        """RBAC + ``hr_company_wide_or_active_hr_delegation`` (SPEC/13 row 21)."""
        if permission not in profile.permissions:
            raise ApplicationError("forbidden", status=403)
        if "hr" in profile.role_codes:
            return
        delegated = any(
            grant.scope in HR_DELEGATION_SCOPES and permission in grant.permissions
            for grant in profile.delegated_grants
        )
        if not delegated:
            raise ApplicationError("forbidden", status=403)

    @staticmethod
    def _delegation_evidence(
        profile: AccessProfile, permission: str
    ) -> tuple[UUID | None, UUID | None]:
        """Return ``(delegation_id, on_behalf_of_user_id)`` when acting through a grant."""
        if "hr" in profile.role_codes:
            return None, None
        for grant in profile.delegated_grants:
            if grant.scope in HR_DELEGATION_SCOPES and permission in grant.permissions:
                return grant.delegation_id, grant.delegator_user_id
        return None, None

    def _audit(
        self,
        uow: OffboardingUnitOfWork,
        *,
        profile: AccessProfile | None,
        organization_id: UUID | None = None,
        now: datetime,
        action: str,
        entity_type: str,
        entity_id: UUID | None,
        after_state: Mapping[str, Any] | None = None,
        request_id: str | None = None,
        actor_type: str = "user",
        delegation_id: UUID | None = None,
        on_behalf_of_user_id: UUID | None = None,
    ) -> None:
        resolved_org = (
            profile.organization_id
            if profile is not None
            else organization_id
            if organization_id is not None
            else _missing_organization()
        )
        uow.audit.append(
            AuditRecord(
                organization_id=resolved_org,
                action=action,
                entity_type=entity_type,
                actor_type=actor_type,  # type: ignore[arg-type]
                actor_user_id=profile.user_id if profile is not None else None,
                actor_role=profile.primary_role_code if profile is not None else None,
                occurred_at=now,
                entity_id=entity_id,
                after_state=dict(after_state) if after_state else None,
                outcome="success",
                request_id=request_id,
                delegation_id=delegation_id,
                on_behalf_of_user_id=on_behalf_of_user_id,
            )
        )

    def _publish(
        self,
        uow: OffboardingUnitOfWork,
        aggregate: AggregateRoot[Any],
        *,
        organization_id: UUID,
    ) -> None:
        for event in aggregate.pull_events():
            uow.events.append(event, organization_id=organization_id)

    def _claim(
        self,
        uow: OffboardingUnitOfWork,
        *,
        profile: AccessProfile,
        idempotency_key: str,
        request_hash: str,
        method: str,
        path: str,
        now: datetime,
    ) -> OffboardingMutation | None:
        replay = uow.idempotency.begin(
            organization_id=profile.organization_id,
            principal_id=profile.user_id,
            method=method,
            path=path,
            key=idempotency_key,
            request_hash=request_hash,
            now=now,
            ttl=self._ttl(),
        )
        if replay is None:
            return None
        return OffboardingMutation(
            body=dict(replay.response_body or {}),
            status_code=replay.response_status or 200,
            replayed=True,
            headers={"Idempotency-Replayed": "true"},
        )

    def _complete(
        self,
        uow: OffboardingUnitOfWork,
        *,
        profile: AccessProfile,
        idempotency_key: str,
        body: Mapping[str, object],
        status_code: int,
        now: datetime,
    ) -> OffboardingMutation:
        uow.idempotency.complete(
            principal_id=profile.user_id,
            key=idempotency_key,
            response_status=status_code,
            response_body=dict(body),
            now=now,
        )
        return OffboardingMutation(body=dict(body), status_code=status_code)


def _missing_organization() -> UUID:
    raise ApplicationError("organization_required", status=500)


def position_kind_for(profile: AccessProfile) -> PositionKind:
    """Map the resolved RBAC role to the art. 85 notice group."""
    return position_kind_for_roles(profile.role_codes)


def position_kind_for_roles(role_codes: tuple[str, ...]) -> PositionKind:
    roles = set(role_codes)
    if "accountant" in roles:
        return PositionKind.CHIEF_ACCOUNTANT
    if {"director", "manager"} & roles:
        return PositionKind.HEAD_OF_UNIT
    return PositionKind.EMPLOYEE


def termination_reason_for(reason: OffboardingReason) -> TerminationReason:
    mapping = {
        OffboardingReason.RESIGNATION: TerminationReason.RESIGNATION,
        OffboardingReason.MUTUAL_AGREEMENT: TerminationReason.MUTUAL_AGREEMENT,
        OffboardingReason.FIXED_TERM_END: TerminationReason.FIXED_TERM_END,
        OffboardingReason.PROBATION_FAIL: TerminationReason.PROBATION_FAIL,
        OffboardingReason.DISMISSAL: TerminationReason.DISMISSAL,
    }
    return mapping[reason]


def request_no(now: datetime) -> str:
    return f"REQ-{now.year}-{uuid4().hex[:6].upper()}"


def money(amount: Decimal, currency: str) -> dict[str, str]:
    return {"amount": f"{amount:.2f}", "currency": currency}
