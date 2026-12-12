"""Administration bounded context: configurable roles and assignments."""

from staffloop.domain.administration.assignment import AssignmentScope, UserRoleAssignment
from staffloop.domain.administration.role import Permission, Role, RoleScopeKind

__all__ = ["AssignmentScope", "Permission", "Role", "RoleScopeKind", "UserRoleAssignment"]
