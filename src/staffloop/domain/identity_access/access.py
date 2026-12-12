"""Pure authorization policy: permissions, ABAC scopes, SoD and approval routing.

The policy is deterministic and side-effect free. The application layer loads roles,
assignments, delegations, and the reporting line from repositories and passes them in;
this module decides. It is the single place where SPEC/13_RBAC_MATRIX.md §5–§7 is encoded.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from enum import StrEnum
from uuid import UUID

from staffloop.domain.shared.errors import DomainError, InvariantViolation

PermissionSet = frozenset[str]


class AccessScope(StrEnum):
    """ABAC scope of one role assignment."""

    SELF = "self"
    ORG_UNIT_SUBTREE = "org_unit_subtree"
    COMPANY = "company"
    FINANCE = "finance"
    ASSIGNMENT = "assignment"


class AuthorizationDenied(DomainError):
    """A resolved principal is not allowed to perform the operation.

    ``status`` follows SPEC/13_RBAC_MATRIX.md §11: 403 for a known resource and a missing
    permission or SoD rule, 404 for an out-of-scope identifier (no existence leak), and 409
    for an approval that cannot be routed without inventing an approver.
    """

    def __init__(
        self,
        code: str,
        *,
        status: int = 403,
        details: Mapping[str, object] | None = None,
    ) -> None:
        self.status = status
        super().__init__(code, details=details)


# Delegation is a business scope; it maps to the resources it may exercise. ``all`` is the
# whole delegator permission set, narrowed nothing.
DELEGATION_SCOPE_RESOURCES: Mapping[str, frozenset[str]] = {
    "all": frozenset({"*"}),
    "leave": frozenset({"leave", "balance", "calendar"}),
    "sick": frozenset({"absence", "balance", "calendar"}),
    "hiring": frozenset({"hiring", "document"}),
    "offboarding": frozenset({"offboarding", "document"}),
    "documents": frozenset({"document", "dossier"}),
    "policies": frozenset({"policy"}),
}

_ROLE_AGENT_SCOPES: Mapping[str, frozenset[str]] = {
    "employee": frozenset({"employee"}),
    "manager": frozenset({"employee", "manager"}),
    "director": frozenset({"employee", "manager", "director"}),
    "hr": frozenset({"employee", "hr"}),
    "accountant": frozenset({"employee", "accountant"}),
    "owner": frozenset({"director"}),
}

_HR_DELEGATION_SCOPES = frozenset({"all", "hiring", "offboarding", "documents"})

# SPEC/13 §6.4: the accountant never receives medical, dossier, document, or audit data.
# The veto applies to the effective set, including a delegation and any admin-granted
# permission on the accountant role.
ACCOUNTANT_FORBIDDEN_PERMISSIONS: PermissionSet = frozenset(
    {
        "absence.read_medical",
        "dossier.download",
        "document.read",
        "document.generate",
        "document.download",
        "audit.read",
        "audit.verify",
    }
)


def strip_accountant_permissions(permissions: PermissionSet) -> PermissionSet:
    """Remove data classes the accountant role may never see."""
    return permissions - ACCOUNTANT_FORBIDDEN_PERMISSIONS


@dataclass(frozen=True, slots=True)
class RoleGrant:
    """One active assignment of a role to a user."""

    role_code: str
    permissions: PermissionSet
    scope_type: AccessScope
    scope_id: UUID | None = None

    def __post_init__(self) -> None:
        if self.scope_type is AccessScope.ORG_UNIT_SUBTREE and self.scope_id is None:
            raise InvariantViolation("role_grant.scope_id.required")

    def covers_employee(
        self,
        *,
        target_employee_id: UUID | None,
        target_org_unit_id: UUID | None,
        own_employee_id: UUID | None,
        subtree_unit_ids: Iterable[UUID],
    ) -> bool:
        """Whether this grant's ABAC scope reaches the target employee."""
        if target_employee_id is not None and target_employee_id == own_employee_id:
            return True
        if target_org_unit_id is None:
            return False
        if self.scope_type in (AccessScope.COMPANY, AccessScope.FINANCE):
            return True
        if self.scope_type is AccessScope.ORG_UNIT_SUBTREE:
            return target_org_unit_id in set(subtree_unit_ids)
        return False


@dataclass(frozen=True, slots=True)
class DelegatedGrant:
    """Permissions borrowed from a delegator through an active delegation rule."""

    delegation_id: UUID
    delegator_user_id: UUID
    scope: str
    permissions: PermissionSet


@dataclass(frozen=True, slots=True)
class AccessGrant:
    """Resolved effective access for one authenticated principal."""

    user_id: UUID
    employee_id: UUID | None
    role_codes: tuple[str, ...]
    role_grants: tuple[RoleGrant, ...]
    delegated_grants: tuple[DelegatedGrant, ...] = ()
    agent_token_scopes: frozenset[str] | None = None

    @property
    def permissions(self) -> PermissionSet:
        delegated: set[str] = set()
        for delegated_grant in self.delegated_grants:
            delegated |= delegated_grant.permissions
        own: set[str] = set()
        for role_grant in self.role_grants:
            own |= role_grant.permissions
        return frozenset(own | delegated)

    @property
    def delegated_user_ids(self) -> tuple[UUID, ...]:
        return tuple(grant.delegator_user_id for grant in self.delegated_grants)

    @property
    def scopes(self) -> frozenset[str]:
        result: set[str] = set()
        for role_code in self.role_codes:
            result |= _ROLE_AGENT_SCOPES.get(role_code, frozenset())
        if any(grant.scope in _HR_DELEGATION_SCOPES for grant in self.delegated_grants):
            result.add("hr")
        if self.agent_token_scopes is not None:
            result &= set(self.agent_token_scopes)
        return frozenset(result)

    def permits_employee(
        self,
        permission: str,
        *,
        target_employee_id: UUID | None,
        target_org_unit_id: UUID | None,
        own_employee_id: UUID | None,
        subtree_by_scope: Mapping[UUID, Iterable[UUID]],
    ) -> bool:
        """One grant must carry both the permission and the target scope.

        A delegated permission may be exercised only inside a role scope the actor already
        holds; delegation adds authority, never scope.
        """
        if not self.has_permission(permission):
            return False
        for grant in self.role_grants:
            if permission not in grant.permissions:
                continue
            subtree = subtree_by_scope.get(grant.scope_id, ()) if grant.scope_id else ()
            if grant.covers_employee(
                target_employee_id=target_employee_id,
                target_org_unit_id=target_org_unit_id,
                own_employee_id=own_employee_id,
                subtree_unit_ids=subtree,
            ):
                return True
        if any(permission in delegated.permissions for delegated in self.delegated_grants):
            return any(
                grant.covers_employee(
                    target_employee_id=target_employee_id,
                    target_org_unit_id=target_org_unit_id,
                    own_employee_id=own_employee_id,
                    subtree_unit_ids=(
                        subtree_by_scope.get(grant.scope_id, ()) if grant.scope_id else ()
                    ),
                )
                for grant in self.role_grants
            )
        return False

    def has_permission(self, code: str) -> bool:
        return code in self.permissions

    def has_permission_in_scope(self, code: str, scope_type: AccessScope) -> bool:
        """True when one role grant carries both the permission and the required scope.

        Delegated permissions never satisfy a company-global requirement on their own: the
        actor must hold the capability directly at the required scope.
        """
        return any(
            code in grant.permissions and grant.scope_type is scope_type
            for grant in self.role_grants
        )

    def has_scope(self, scope_type: AccessScope) -> bool:
        return any(grant.scope_type is scope_type for grant in self.role_grants)


def delegated_permissions(scope: str, delegator_permissions: Iterable[str]) -> PermissionSet:
    """Narrow the delegator's permissions to one delegation scope.

    A delegation never grants a permission the delegator did not hold. An unknown scope is
    rejected by the aggregate; here it simply grants nothing, so a bad row cannot over-grant.
    """
    resources = DELEGATION_SCOPE_RESOURCES.get(scope)
    if resources is None:
        return frozenset()
    if "*" in resources:
        return frozenset(delegator_permissions)
    return frozenset(code for code in delegator_permissions if code.partition(".")[0] in resources)


def assert_permission(
    grant: AccessGrant, permission: str, *, scope_type: AccessScope | None = None
) -> None:
    """Deny when the effective grant does not contain the permission code.

    Company-global capabilities (``admin.*``) pass ``scope_type=COMPANY`` so a narrowed
    assignment cannot administer the whole organisation.
    """
    allowed = (
        grant.has_permission_in_scope(permission, scope_type)
        if scope_type is not None
        else grant.has_permission(permission)
    )
    if not allowed:
        raise AuthorizationDenied(
            "forbidden",
            details={"permission": permission, "roles": list(grant.role_codes)},
        )


def assert_employee_access(
    grant: AccessGrant,
    *,
    permission: str,
    target_employee_id: UUID | None,
    target_org_unit_id: UUID | None,
    own_employee_id: UUID | None,
    subtree_unit_ids: Iterable[UUID] = (),
    subtree_by_scope: Mapping[UUID, Iterable[UUID]] | None = None,
) -> None:
    """Apply the ABAC filter after the permission check.

    A single role grant must carry both the permission and the target scope. Out-of-scope
    identifiers return 404 so the caller cannot probe existence.
    """
    scope_map = subtree_by_scope
    if scope_map is None:
        scope_map = {
            grant.scope_id: subtree_unit_ids
            for grant in grant.role_grants
            if grant.scope_id is not None
        }
    if not grant.permits_employee(
        permission,
        target_employee_id=target_employee_id,
        target_org_unit_id=target_org_unit_id,
        own_employee_id=own_employee_id,
        subtree_by_scope=scope_map,
    ):
        raise AuthorizationDenied("not_found", status=404)


def assert_separation_of_duties(
    *,
    actor_user_id: UUID,
    requester_user_id: UUID,
    requester_role_codes: Iterable[str],
    actor_role_codes: Iterable[str],
    routed_approver_user_id: UUID | None,
    acting_for_user_ids: Iterable[UUID] = (),
) -> None:
    """Enforce SoD-01…SoD-06 after permissions are resolved.

    Order matters: a person cannot decide their own request or the request of the person
    they are acting for (delegation does not create self-approval), then the role-specific
    routing rule applies, then the current-approver check.
    """
    if actor_user_id == requester_user_id or requester_user_id in set(acting_for_user_ids):
        raise AuthorizationDenied("sod_self_approval")
    requester_roles = set(requester_role_codes)
    actor_roles = set(actor_role_codes)
    if "owner" in requester_roles:
        raise AuthorizationDenied("sod_owner_required")
    if "director" in requester_roles and "owner" not in actor_roles:
        raise AuthorizationDenied("sod_owner_required")
    if "hr" in requester_roles and "director" not in actor_roles:
        raise AuthorizationDenied("sod_route_mismatch")
    if routed_approver_user_id is not None and actor_user_id != routed_approver_user_id:
        raise AuthorizationDenied("sod_route_mismatch")


@dataclass(frozen=True, slots=True)
class RouteCandidate:
    """One link in the approval chain, already resolved from persistence."""

    user_id: UUID
    employee_id: UUID | None
    role_codes: tuple[str, ...] = ()
    is_active: bool = True
    is_absent: bool = False
    delegated_to_user_id: UUID | None = None


@dataclass(frozen=True, slots=True)
class ApprovalRoute:
    """Resolved approver and the fallback path that produced it."""

    approver_user_id: UUID
    source: str
    fallback_path: tuple[str, ...]


def resolve_approval_route(
    *,
    requester_user_id: UUID,
    requester_role_codes: Iterable[str],
    manager: RouteCandidate | None,
    manager_manager: RouteCandidate | None,
    director: RouteCandidate | None,
    owner: RouteCandidate | None,
) -> ApprovalRoute:
    """Resolve the approver in the order from SPEC/13_RBAC_MATRIX.md §7.1.

    A requester is never their own approver. An absent approver with an active delegation
    hands the decision to the delegate. If nothing is available the request stays pending:
    the caller receives 409 ``approver_unavailable``; it is never silently auto-approved.
    """
    roles = set(requester_role_codes)
    if "owner" in roles:
        raise AuthorizationDenied("approver_unavailable", status=409)

    if "director" in roles:
        owner_user_id = _available(owner, requester_user_id)
        if owner_user_id is not None:
            return ApprovalRoute(
                approver_user_id=owner_user_id,
                source="owner",
                fallback_path=(),
            )
        raise AuthorizationDenied("approver_unavailable", status=409)

    if "hr" in roles:
        resolved = _resolve(director, requester_user_id, "director", ())
        if resolved is None:
            raise AuthorizationDenied("approver_unavailable", status=409)
        return resolved

    tried: list[str] = []
    for relation, candidate in (
        ("manager", manager),
        ("manager_manager", manager_manager),
        ("director", director),
        ("owner", owner),
    ):
        if candidate is None:
            tried.append(relation)
            continue
        if relation == "owner":
            owner_user_id = _available(candidate, requester_user_id)
            if owner_user_id is not None:
                return ApprovalRoute(
                    approver_user_id=owner_user_id,
                    source="owner",
                    fallback_path=tuple(tried),
                )
            tried.append(relation)
            continue
        resolved = _resolve(candidate, requester_user_id, relation, tuple(tried))
        if resolved is not None:
            return resolved
        tried.append(relation)
    raise AuthorizationDenied("approver_unavailable", status=409)


def _resolve(
    candidate: RouteCandidate | None,
    requester_user_id: UUID,
    relation: str,
    tried: tuple[str, ...],
) -> ApprovalRoute | None:
    if candidate is None or candidate.user_id == requester_user_id:
        return None
    if candidate.is_active and not candidate.is_absent:
        return ApprovalRoute(
            approver_user_id=candidate.user_id,
            source=relation,
            fallback_path=(*tried, relation),
        )
    delegate = candidate.delegated_to_user_id
    if delegate is not None and delegate != requester_user_id:
        return ApprovalRoute(
            approver_user_id=delegate,
            source="delegation",
            fallback_path=(*tried, relation),
        )
    return None


def _available(candidate: RouteCandidate | None, requester_user_id: UUID) -> UUID | None:
    if candidate is None or candidate.user_id == requester_user_id:
        return None
    if candidate.is_active and not candidate.is_absent:
        return candidate.user_id
    delegate = candidate.delegated_to_user_id
    return delegate if delegate is not None and delegate != requester_user_id else None


def agent_scopes_for_roles(
    role_codes: Iterable[str], *, delegated_scope: str | None = None
) -> set[str]:
    """Map role codes to the agent capability bundles returned by ``GET /me``."""
    scopes: set[str] = set()
    for role_code in role_codes:
        scopes |= _ROLE_AGENT_SCOPES.get(role_code, frozenset())
    if delegated_scope in _HR_DELEGATION_SCOPES:
        scopes.add("hr")
    return scopes
