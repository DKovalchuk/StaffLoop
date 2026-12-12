"""Identity & access bounded context: accounts, identities, credentials, sessions, access."""

from staffloop.domain.identity_access.access import (
    AccessGrant,
    AccessScope,
    ApprovalRoute,
    AuthorizationDenied,
    DelegatedGrant,
    RoleGrant,
    RouteCandidate,
    agent_scopes_for_roles,
    assert_employee_access,
    assert_permission,
    assert_separation_of_duties,
    delegated_permissions,
    resolve_approval_route,
)
from staffloop.domain.identity_access.credential import LocalCredential
from staffloop.domain.identity_access.delegation import (
    DelegationReason,
    DelegationRule,
    DelegationScope,
)
from staffloop.domain.identity_access.session import UserSession
from staffloop.domain.identity_access.user import AuthIdentity, User, UserStatus

__all__ = [
    "AccessGrant",
    "AccessScope",
    "ApprovalRoute",
    "AuthIdentity",
    "AuthorizationDenied",
    "DelegatedGrant",
    "DelegationReason",
    "DelegationRule",
    "DelegationScope",
    "LocalCredential",
    "RoleGrant",
    "RouteCandidate",
    "User",
    "UserSession",
    "UserStatus",
    "agent_scopes_for_roles",
    "assert_employee_access",
    "assert_permission",
    "assert_separation_of_duties",
    "delegated_permissions",
    "resolve_approval_route",
]
