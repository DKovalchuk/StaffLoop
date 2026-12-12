"""Explicit mappers for roles and scoped assignments."""

from __future__ import annotations

from typing import Any

from staffloop.domain.administration.assignment import AssignmentScope, UserRoleAssignment
from staffloop.domain.administration.role import Role, RoleScopeKind


def role_to_domain(role_row: Any, permission_codes: list[str]) -> Role:
    return Role.reconstitute(
        id=role_row.id,
        version=role_row.version,
        organization_id=role_row.organization_id,
        code=role_row.code,
        scope_kind=RoleScopeKind(role_row.scope_kind),
        rank=role_row.rank,
        is_system=role_row.is_system,
        permission_codes=frozenset(permission_codes),
    )


def role_to_row(role: Role) -> dict[str, Any]:
    return {
        "id": role.id,
        "organization_id": role.organization_id,
        "code": role.code,
        "scope_kind": role.scope_kind.value,
        "rank": role.rank,
        "is_system": role.is_system,
        "version": role.version,
    }


def assignment_to_domain(row: Any) -> UserRoleAssignment:
    return UserRoleAssignment.reconstitute(
        id=row.id,
        version=row.version,
        user_id=row.user_id,
        role_id=row.role_id,
        scope_type=AssignmentScope(row.scope_type),
        scope_id=row.scope_id,
        valid_from=row.valid_from,
        valid_to=row.valid_to,
        granted_by_user_id=row.granted_by_user_id,
        reason=row.reason,
    )


def assignment_to_row(assignment: UserRoleAssignment) -> dict[str, Any]:
    return {
        "id": assignment.id,
        "user_id": assignment.user_id,
        "role_id": assignment.role_id,
        "scope_type": assignment.scope_type.value,
        "scope_id": assignment.scope_id,
        "valid_from": assignment.valid_from,
        "valid_to": assignment.valid_to,
        "granted_by_user_id": assignment.granted_by_user_id,
        "reason": assignment.reason,
        "version": assignment.version,
    }
