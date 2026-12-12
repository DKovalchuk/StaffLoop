"""Application authorization service.

Loads the effective access grant, applies the pure policy, and audits every denial. T06
reuses ``assert_decision`` and ``route`` when it implements the request/approval flows; T03
exposes the same decisions to tests and to the administration API.
"""

from __future__ import annotations

from datetime import date, datetime
from uuid import UUID

from staffloop.application.ports.identity import (
    AccessProfile,
    AuthenticationFailed,
    UnitOfWork,
    UnitOfWorkFactory,
)
from staffloop.core.clock import Clock
from staffloop.domain.identity_access.access import (
    AccessGrant,
    AccessScope,
    ApprovalRoute,
    AuthorizationDenied,
    RouteCandidate,
    assert_employee_access,
    assert_permission,
    assert_separation_of_duties,
    resolve_approval_route,
)
from staffloop.domain.platform.audit import AuditRecord
from staffloop.domain.shared.errors import DomainError


class AuthorizationService:
    """Resolve access grants and enforce RBAC, ABAC, SoD, and routing."""

    def __init__(self, uow_factory: UnitOfWorkFactory, *, clock: Clock) -> None:
        self._uow_factory = uow_factory
        self._clock = clock

    def profile(self, user_id: UUID) -> AccessProfile:
        now = self._now()
        with self._uow_factory() as uow:
            profile = uow.directory.load_profile(user_id, now=now)
        if profile is None:
            raise AuthenticationFailed("authentication_required")
        if not profile.is_active:
            raise AuthenticationFailed("user_disabled", status=403)
        return profile

    def require(
        self, user_id: UUID, permission: str, *, request_id: str | None = None
    ) -> AccessGrant:
        """Return the grant when the permission is held; audit and raise otherwise."""
        now = self._now()
        with self._uow_factory() as uow:
            profile = self._load_profile(uow, user_id)
            grant = profile.grant()
            required_scope = AccessScope.COMPANY if permission.startswith("admin.") else None
            try:
                assert_permission(grant, permission, scope_type=required_scope)
            except AuthorizationDenied as denied:
                self._audit_denial(uow, profile, now, "authorize", denied, request_id=request_id)
                uow.commit()
                raise
        return grant

    def require_employee(
        self,
        actor_user_id: UUID,
        *,
        permission: str,
        target_employee_id: UUID,
        request_id: str | None = None,
    ) -> AccessGrant:
        """Apply the permission and the ABAC employee scope for one target employee."""
        now = self._now()
        with self._uow_factory() as uow:
            profile = self._load_profile(uow, actor_user_id)
            grant = profile.grant()
            target = uow.directory.employee(target_employee_id)
            if target is None:
                denied = AuthorizationDenied("not_found", status=404)
                self._audit_denial(
                    uow,
                    profile,
                    now,
                    "authorize_employee",
                    denied,
                    request_id=request_id,
                    entity_type="employee",
                    entity_id=target_employee_id,
                )
                uow.commit()
                raise denied
            try:
                assert_permission(grant, permission)
                if target.employee_id == profile.employee_id:
                    return grant
                subtree_by_scope = {
                    role_grant.scope_id: uow.directory.subtree_unit_ids(role_grant.scope_id)
                    for role_grant in grant.role_grants
                    if role_grant.scope_id is not None
                    and role_grant.scope_type is AccessScope.ORG_UNIT_SUBTREE
                }
                assert_employee_access(
                    grant,
                    permission=permission,
                    target_employee_id=target.employee_id,
                    target_org_unit_id=target.org_unit_id,
                    own_employee_id=profile.employee_id,
                    subtree_by_scope=subtree_by_scope,
                )
            except AuthorizationDenied as denied:
                self._audit_denial(
                    uow,
                    profile,
                    now,
                    "authorize_employee",
                    denied,
                    request_id=request_id,
                    entity_type="employee",
                    entity_id=target_employee_id,
                )
                uow.commit()
                raise
        return grant

    def assert_decision(
        self,
        actor_user_id: UUID,
        *,
        requester_user_id: UUID,
        routed_approver_user_id: UUID | None,
        on_behalf_of_user_id: UUID | None = None,
        request_id: str | None = None,
    ) -> None:
        """Enforce SoD-01…SoD-06 for a decision; the caller owns the mutation audit."""
        now = self._now()
        with self._uow_factory() as uow:
            actor = self._load_profile(uow, actor_user_id)
            requester = self._load_profile(uow, requester_user_id)
            try:
                assert_separation_of_duties(
                    actor_user_id=actor.user_id,
                    requester_user_id=requester.user_id,
                    requester_role_codes=requester.role_codes,
                    actor_role_codes=actor.role_codes,
                    routed_approver_user_id=routed_approver_user_id,
                    acting_for_user_ids=(
                        (on_behalf_of_user_id,) if on_behalf_of_user_id is not None else ()
                    ),
                )
            except AuthorizationDenied as denied:
                self._audit_denial(
                    uow,
                    actor,
                    now,
                    "decide_request",
                    denied,
                    request_id=request_id,
                    entity_type="user",
                    entity_id=requester.user_id,
                )
                uow.commit()
                raise

    def route(self, requester_user_id: UUID, *, on_date: date | None = None) -> ApprovalRoute:
        """Resolve the approval chain for one requester (AC-06/AC-09)."""
        now = self._now()
        decision_date = on_date or now.date()
        with self._uow_factory() as uow:
            requester = self._load_profile(uow, requester_user_id)
            own_employee = uow.directory.employee_for_user(requester_user_id)
            manager = self._candidate_for_employee(
                uow, own_employee.manager_employee_id if own_employee else None, now, decision_date
            )
            manager_manager = None
            if manager is not None and manager.employee_id is not None:
                manager_employee = uow.directory.employee(manager.employee_id)
                if manager_employee is not None:
                    manager_manager = self._candidate_for_employee(
                        uow, manager_employee.manager_employee_id, now, decision_date
                    )
            director = self._candidate_for_role(
                uow, requester.organization_id, "director", now, decision_date
            )
            owner = self._candidate_for_role(
                uow, requester.organization_id, "owner", now, decision_date
            )
            return resolve_approval_route(
                requester_user_id=requester_user_id,
                requester_role_codes=requester.role_codes,
                manager=manager,
                manager_manager=manager_manager,
                director=director,
                owner=owner,
            )

    def _candidate_for_employee(
        self,
        uow: UnitOfWork,
        employee_id: UUID | None,
        now: datetime,
        on_date: date,
    ) -> RouteCandidate | None:
        if employee_id is None:
            return None
        employee = uow.directory.employee(employee_id)
        if employee is None or employee.user_id is None:
            return None
        return RouteCandidate(
            user_id=employee.user_id,
            employee_id=employee.employee_id,
            is_active=employee.user_active,
            is_absent=uow.directory.is_absent_on(employee.employee_id, on_date),
            delegated_to_user_id=uow.directory.active_delegate_for(
                employee.user_id, now=now, on_date=on_date
            ),
        )

    def _candidate_for_role(
        self,
        uow: UnitOfWork,
        organization_id: UUID,
        role_code: str,
        now: datetime,
        on_date: date,
    ) -> RouteCandidate | None:
        fallback: RouteCandidate | None = None
        for user_id in uow.directory.user_ids_for_role(organization_id, role_code, now=now):
            employee = uow.directory.employee_for_user(user_id)
            candidate = RouteCandidate(
                user_id=user_id,
                employee_id=employee.employee_id if employee is not None else None,
                role_codes=(role_code,),
                is_active=uow.directory.user_is_active(user_id),
                is_absent=(
                    uow.directory.is_absent_on(employee.employee_id, on_date)
                    if employee is not None
                    else False
                ),
                delegated_to_user_id=uow.directory.active_delegate_for(
                    user_id, now=now, on_date=on_date
                ),
            )
            if fallback is None:
                fallback = candidate
            if candidate.is_active and not candidate.is_absent:
                return candidate
            if candidate.delegated_to_user_id is not None:
                return candidate
        return fallback

    def _load_profile(self, uow: UnitOfWork, user_id: UUID) -> AccessProfile:
        profile = uow.directory.load_profile(user_id, now=self._now())
        if profile is None:
            raise AuthenticationFailed("authentication_required")
        if not profile.is_active:
            raise AuthenticationFailed("user_disabled", status=403)
        return profile

    def _audit_denial(
        self,
        uow: UnitOfWork,
        profile: AccessProfile,
        now: datetime,
        action: str,
        denied: DomainError,
        *,
        request_id: str | None = None,
        entity_type: str = "permission",
        entity_id: UUID | None = None,
    ) -> None:
        status = getattr(denied, "status", 403)
        uow.audit.append(
            AuditRecord(
                organization_id=profile.organization_id,
                action=action,
                entity_type=entity_type,
                entity_id=entity_id,
                actor_type="user",
                actor_user_id=profile.user_id,
                actor_role=profile.primary_role_code,
                occurred_at=now,
                outcome="denied",
                error_code=denied.code,
                request_id=request_id,
                after_state={"status": status},
            )
        )

    def _now(self) -> datetime:
        return self._clock.now()
