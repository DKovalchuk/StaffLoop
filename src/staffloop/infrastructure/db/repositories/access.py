"""Read models for access resolution, ABAC, and approval routing.

The directory returns plain DTOs; it never leaks ORM rows or SQLAlchemy objects into the
application layer. All statements are parameterized.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.orm import Session

from staffloop.application.ports.identity import (
    AccessProfile,
    ApplicationError,
    DirectoryEmployee,
)
from staffloop.domain.identity_access.access import (
    AccessScope,
    DelegatedGrant,
    RoleGrant,
    delegated_permissions,
    strip_accountant_permissions,
)


class SqlAccessDirectory:
    """SQL implementation of the ABAC and routing read model."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def default_organization_id(self) -> UUID:
        organization_id: UUID | None = self._session.execute(
            text("SELECT id FROM organizations ORDER BY created_at, id LIMIT 1")
        ).scalar_one_or_none()
        if organization_id is None:
            raise ApplicationError("organization_required", status=500)
        return organization_id

    def load_profile(self, user_id: UUID, *, now: datetime) -> AccessProfile | None:
        user = self._session.execute(
            text(
                "SELECT u.id, u.organization_id, u.person_id, u.status, u.version, "
                "u.preferred_locale, p.email, p.first_name, p.last_name "
                "FROM users u JOIN people p ON p.id = u.person_id WHERE u.id = :user_id"
            ),
            {"user_id": user_id},
        ).one_or_none()
        if user is None:
            return None
        employee = self._session.execute(
            text(
                "SELECT id, org_unit_id FROM employees "
                "WHERE organization_id = :org AND person_id = :person AND status <> 'alumni' "
                "ORDER BY hire_date DESC LIMIT 1"
            ),
            {"org": user.organization_id, "person": user.person_id},
        ).one_or_none()
        role_grants = self._role_grants(user_id, now)
        delegated = self._delegated_grants(user_id, now)
        if any(grant.role_code == "accountant" for grant in role_grants):
            role_grants = [
                RoleGrant(
                    role_code=grant.role_code,
                    permissions=strip_accountant_permissions(grant.permissions),
                    scope_type=grant.scope_type,
                    scope_id=grant.scope_id,
                )
                for grant in role_grants
            ]
            delegated = [
                DelegatedGrant(
                    delegation_id=grant.delegation_id,
                    delegator_user_id=grant.delegator_user_id,
                    scope=grant.scope,
                    permissions=strip_accountant_permissions(grant.permissions),
                )
                for grant in delegated
            ]
        org_unit_ids: tuple[UUID, ...] = (employee.org_unit_id,) if employee is not None else ()
        display_name = f"{user.first_name} {user.last_name}".strip()
        return AccessProfile(
            user_id=user.id,
            organization_id=user.organization_id,
            person_id=user.person_id,
            user_version=user.version,
            email=user.email or "",
            display_name=display_name,
            employee_id=employee.id if employee is not None else None,
            org_unit_ids=org_unit_ids,
            role_codes=tuple(grant.role_code for grant in role_grants),
            primary_role_code=role_grants[0].role_code if role_grants else None,
            role_grants=tuple(role_grants),
            delegated_grants=tuple(delegated),
            preferred_locale=user.preferred_locale or "ru",
            is_active=user.status == "active",
        )

    def employee_for_user(self, user_id: UUID) -> DirectoryEmployee | None:
        row = self._session.execute(
            text(
                "SELECT e.id, e.organization_id, e.org_unit_id, e.manager_employee_id, "
                "u.id AS user_id, u.status "
                "FROM employees e JOIN users u "
                "ON u.person_id = e.person_id AND u.organization_id = e.organization_id "
                "WHERE u.id = :user_id AND e.status <> 'alumni' "
                "ORDER BY e.hire_date DESC LIMIT 1"
            ),
            {"user_id": user_id},
        ).one_or_none()
        return _directory_employee(row) if row is not None else None

    def employee(self, employee_id: UUID) -> DirectoryEmployee | None:
        row = self._session.execute(
            text(
                "SELECT e.id, e.organization_id, e.org_unit_id, e.manager_employee_id, "
                "u.id AS user_id, u.status "
                "FROM employees e LEFT JOIN users u "
                "ON u.person_id = e.person_id AND u.organization_id = e.organization_id "
                "WHERE e.id = :employee_id"
            ),
            {"employee_id": employee_id},
        ).one_or_none()
        return _directory_employee(row) if row is not None else None

    def user_is_active(self, user_id: UUID) -> bool:
        status: str | None = self._session.execute(
            text("SELECT status FROM users WHERE id = :user_id"), {"user_id": user_id}
        ).scalar_one_or_none()
        return status == "active"

    def user_ids_for_role(
        self, organization_id: UUID, role_code: str, *, now: datetime
    ) -> tuple[UUID, ...]:
        rows = self._session.execute(
            text(
                "SELECT u.id FROM users u "
                "JOIN user_role_assignments a ON a.user_id = u.id "
                "JOIN roles r ON r.id = a.role_id "
                "WHERE u.organization_id = :org AND r.code = :role_code "
                "AND u.status = 'active' "
                "AND a.valid_from <= :now AND (a.valid_to IS NULL OR :now < a.valid_to) "
                "ORDER BY u.id"
            ),
            {"org": organization_id, "role_code": role_code, "now": now},
        ).all()
        return tuple(row.id for row in rows)

    def is_absent_on(self, employee_id: UUID, on_date: date) -> bool:
        found = self._session.execute(
            text(
                "SELECT 1 FROM absences "
                "WHERE employee_id = :employee_id AND status IN ('planned', 'active') "
                "AND starts_on <= :on_date AND ends_on >= :on_date LIMIT 1"
            ),
            {"employee_id": employee_id, "on_date": on_date},
        ).scalar_one_or_none()
        return found is not None

    def subtree_unit_ids(self, org_unit_id: UUID) -> tuple[UUID, ...]:
        rows = self._session.execute(
            text(
                "SELECT child.id FROM org_units child "
                "JOIN org_units root ON root.id = :org_unit_id "
                "WHERE child.organization_id = root.organization_id "
                "AND child.path LIKE root.path || '%' "
                "ORDER BY child.path"
            ),
            {"org_unit_id": org_unit_id},
        ).all()
        return tuple(row.id for row in rows)

    def active_delegate_for(
        self, delegator_user_id: UUID, *, now: datetime, on_date: date
    ) -> UUID | None:
        rows = self._session.execute(
            text(
                "SELECT d.delegate_user_id FROM delegation_rules d "
                "JOIN users delegate ON delegate.id = d.delegate_user_id "
                "WHERE d.delegator_user_id = :delegator "
                "AND d.is_active AND d.revoked_at IS NULL "
                "AND d.starts_at <= :now AND :now < d.ends_at "
                "AND d.scope IN ('all', 'leave') AND delegate.status = 'active' "
                "ORDER BY d.starts_at, d.id"
            ),
            {"delegator": delegator_user_id, "now": now},
        ).all()
        for row in rows:
            employee = self.employee_for_user(row.delegate_user_id)
            if employee is None or not self.is_absent_on(employee.employee_id, on_date):
                return row.delegate_user_id
        return None

    def _role_grants(self, user_id: UUID, now: datetime) -> list[RoleGrant]:
        rows = self._session.execute(
            text(
                "SELECT r.id, r.code, r.scope_kind, r.rank, a.scope_type, a.scope_id, "
                "rp.permission_code "
                "FROM user_role_assignments a "
                "JOIN roles r ON r.id = a.role_id "
                "LEFT JOIN role_permissions rp ON rp.role_id = r.id "
                "WHERE a.user_id = :user_id "
                "AND a.valid_from <= :now AND (a.valid_to IS NULL OR :now < a.valid_to) "
                "ORDER BY r.rank DESC, r.code"
            ),
            {"user_id": user_id, "now": now},
        ).all()
        grants: dict[UUID, tuple[Any, set[str], UUID | None]] = {}
        for row in rows:
            if row.id not in grants:
                grants[row.id] = (row, set(), row.scope_id)
            if row.permission_code:
                grants[row.id][1].add(row.permission_code)
        result: list[RoleGrant] = []
        for row, permissions, scope_id in grants.values():
            scope_type = _effective_scope(row.scope_kind, row.scope_type)
            if scope_type is AccessScope.ORG_UNIT_SUBTREE and scope_id is None:
                # Incompatible assignment data fails closed instead of widening or crashing.
                scope_type = AccessScope.SELF
            result.append(
                RoleGrant(
                    role_code=row.code,
                    permissions=frozenset(permissions),
                    scope_type=scope_type,
                    scope_id=scope_id,
                )
            )
        return result

    def _delegated_grants(self, user_id: UUID, now: datetime) -> list[DelegatedGrant]:
        rows = self._session.execute(
            text(
                "SELECT d.id, d.delegator_user_id, d.scope FROM delegation_rules d "
                "JOIN users delegate ON delegate.id = d.delegate_user_id "
                "WHERE d.delegate_user_id = :user_id "
                "AND d.is_active AND d.revoked_at IS NULL "
                "AND d.starts_at <= :now AND :now < d.ends_at "
                "AND delegate.status = 'active' "
                "ORDER BY d.starts_at, d.id"
            ),
            {"user_id": user_id, "now": now},
        ).all()
        delegated: list[DelegatedGrant] = []
        for row in rows:
            permissions = self._permissions_for_user(row.delegator_user_id, now)
            delegated.append(
                DelegatedGrant(
                    delegation_id=row.id,
                    delegator_user_id=row.delegator_user_id,
                    scope=row.scope,
                    permissions=delegated_permissions(row.scope, permissions),
                )
            )
        return delegated

    def _permissions_for_user(self, user_id: UUID, now: datetime) -> frozenset[str]:
        rows = self._session.execute(
            text(
                "SELECT DISTINCT rp.permission_code FROM user_role_assignments a "
                "JOIN role_permissions rp ON rp.role_id = a.role_id "
                "WHERE a.user_id = :user_id "
                "AND a.valid_from <= :now AND (a.valid_to IS NULL OR :now < a.valid_to)"
            ),
            {"user_id": user_id, "now": now},
        ).all()
        return frozenset(row.permission_code for row in rows)


def _directory_employee(row: object) -> DirectoryEmployee:
    values = row._mapping  # type: ignore[attr-defined]
    return DirectoryEmployee(
        employee_id=values["id"],
        organization_id=values["organization_id"],
        user_id=values["user_id"],
        org_unit_id=values["org_unit_id"],
        manager_employee_id=values["manager_employee_id"],
        user_active=values["status"] == "active",
    )


_ASSIGNMENT_SCOPE: dict[str, AccessScope] = {
    "self": AccessScope.SELF,
    "org_unit": AccessScope.ORG_UNIT_SUBTREE,
    "company": AccessScope.COMPANY,
}
_ROLE_SCOPE: dict[str, AccessScope] = {
    "self": AccessScope.SELF,
    "org_unit_subtree": AccessScope.ORG_UNIT_SUBTREE,
    "company": AccessScope.COMPANY,
    "finance": AccessScope.FINANCE,
    "assignment": AccessScope.ASSIGNMENT,
}
_SCOPE_RANK = {
    AccessScope.SELF: 0,
    AccessScope.ASSIGNMENT: 0,
    AccessScope.ORG_UNIT_SUBTREE: 1,
    AccessScope.COMPANY: 2,
    AccessScope.FINANCE: 2,
}


def _effective_scope(role_scope_kind: str, assignment_scope_type: str) -> AccessScope:
    """Scope belongs to the assignment and may only narrow the role's own scope.

    ``roles.scope_kind`` is the ceiling; ``user_role_assignments.scope_type`` is the grant.
    An unknown value fails closed to ``SELF`` so a bad row cannot widen access.
    """
    role_scope = _ROLE_SCOPE.get(role_scope_kind, AccessScope.SELF)
    assignment_scope = _ASSIGNMENT_SCOPE.get(assignment_scope_type, AccessScope.SELF)
    if _SCOPE_RANK[assignment_scope] < _SCOPE_RANK[role_scope]:
        return assignment_scope
    if _SCOPE_RANK[assignment_scope] > _SCOPE_RANK[role_scope]:
        return role_scope
    # Same rank: finance keeps its field-level limitation, otherwise the role scope stands.
    if role_scope is AccessScope.FINANCE:
        return AccessScope.FINANCE
    return assignment_scope
