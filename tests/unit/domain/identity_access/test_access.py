"""Authorization policy: permissions, ABAC scopes, SoD and approval routing (AC-09)."""

from __future__ import annotations

from uuid import UUID, uuid4

import pytest

from staffloop.domain.identity_access.access import (
    AccessGrant,
    AccessScope,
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
from staffloop.domain.shared.errors import InvariantViolation

pytestmark = pytest.mark.unit

ORG = UUID("22000000-0000-4000-8000-000000000001")
MANAGER = UUID("22000000-0000-4000-8000-000000000002")
EMPLOYEE = UUID("22000000-0000-4000-8000-000000000003")
OTHER = UUID("22000000-0000-4000-8000-000000000004")
DIRECTOR = UUID("22000000-0000-4000-8000-000000000005")
OWNER = UUID("22000000-0000-4000-8000-000000000006")
HR = UUID("22000000-0000-4000-8000-000000000007")
DOCS = UUID("22000000-0000-4000-8000-000000000008")
FIN = UUID("22000000-0000-4000-8000-000000000009")
MANAGER_EMPLOYEE = UUID("22000000-0000-4000-8000-00000000000a")
EMPLOYEE_EMPLOYEE = UUID("22000000-0000-4000-8000-00000000000b")
OTHER_EMPLOYEE = UUID("22000000-0000-4000-8000-00000000000c")

LEAVE_PERMISSIONS = frozenset({"leave.request.create", "leave.request.read_own"})
MANAGER_PERMISSIONS = LEAVE_PERMISSIONS | {
    "employee.self.read",
    "employee.read",
    "leave.request.read_team",
    "leave.request.decide",
}
COMPANY_PERMISSIONS = MANAGER_PERMISSIONS | {"calendar.read_company", "payroll.export"}


def manager_grant(*, scope: AccessScope = AccessScope.ORG_UNIT_SUBTREE) -> AccessGrant:
    return AccessGrant(
        user_id=MANAGER,
        employee_id=MANAGER_EMPLOYEE,
        role_codes=("manager",),
        role_grants=(
            RoleGrant(
                role_code="manager",
                permissions=MANAGER_PERMISSIONS,
                scope_type=scope,
                scope_id=DOCS,
            ),
        ),
    )


def test_delegated_permissions_are_capped_by_the_delegation_scope() -> None:
    delegator = frozenset(
        {
            "employee.read",
            "leave.request.decide",
            "payroll.export",
            "absence.read_medical",
            "hiring.candidate.read",
        }
    )

    leave = delegated_permissions("leave", delegator)
    assert leave == {"leave.request.decide"}

    hr_scope = delegated_permissions("all", delegator)
    assert hr_scope == delegator


def test_effective_permissions_union_roles_and_active_delegation() -> None:
    grant = AccessGrant(
        user_id=DIRECTOR,
        employee_id=None,
        role_codes=("director",),
        role_grants=(
            RoleGrant(
                role_code="director",
                permissions=frozenset({"leave.request.decide", "policy.read"}),
                scope_type=AccessScope.COMPANY,
            ),
        ),
        delegated_grants=(
            DelegatedGrant(
                delegation_id=uuid4(),
                delegator_user_id=HR,
                scope="all",
                permissions=frozenset({"hiring.candidate.read", "absence.read_medical"}),
            ),
        ),
    )

    assert grant.permissions == {
        "leave.request.decide",
        "policy.read",
        "hiring.candidate.read",
        "absence.read_medical",
    }
    assert grant.delegated_user_ids == (HR,)


def test_permission_absent_from_the_grant_is_forbidden() -> None:
    with pytest.raises(AuthorizationDenied) as denied:
        assert_permission(manager_grant(), "payroll.export")
    assert denied.value.code == "forbidden"
    assert denied.value.status == 403


def test_self_read_is_limited_to_the_own_employee() -> None:
    grant = manager_grant(scope=AccessScope.SELF)

    assert_employee_access(
        grant,
        permission="employee.self.read",
        target_employee_id=MANAGER_EMPLOYEE,
        target_org_unit_id=DOCS,
        own_employee_id=MANAGER_EMPLOYEE,
        subtree_unit_ids=(),
    )
    with pytest.raises(AuthorizationDenied) as denied:
        assert_employee_access(
            grant,
            permission="employee.read",
            target_employee_id=OTHER_EMPLOYEE,
            target_org_unit_id=FIN,
            own_employee_id=MANAGER_EMPLOYEE,
            subtree_unit_ids=(),
        )
    assert denied.value.code == "not_found"
    assert denied.value.status == 404


def test_manager_is_limited_to_the_org_unit_subtree() -> None:
    grant = manager_grant()

    assert_employee_access(
        grant,
        permission="leave.request.read_team",
        target_employee_id=EMPLOYEE_EMPLOYEE,
        target_org_unit_id=DOCS,
        own_employee_id=MANAGER_EMPLOYEE,
        subtree_unit_ids=(DOCS,),
    )
    with pytest.raises(AuthorizationDenied) as denied:
        assert_employee_access(
            grant,
            permission="leave.request.read_team",
            target_employee_id=OTHER_EMPLOYEE,
            target_org_unit_id=FIN,
            own_employee_id=MANAGER_EMPLOYEE,
            subtree_unit_ids=(DOCS,),
        )
    assert denied.value.code == "not_found"


def test_company_scope_reads_across_units_but_never_medical_for_finance() -> None:
    director = AccessGrant(
        user_id=DIRECTOR,
        employee_id=None,
        role_codes=("director",),
        role_grants=(
            RoleGrant(
                role_code="director",
                permissions=COMPANY_PERMISSIONS | {"absence.read_medical"},
                scope_type=AccessScope.COMPANY,
            ),
        ),
    )
    accountant = AccessGrant(
        user_id=OTHER,
        employee_id=None,
        role_codes=("accountant",),
        role_grants=(
            RoleGrant(
                role_code="accountant",
                permissions=frozenset({"absence.read", "payroll.read", "payroll.export"}),
                scope_type=AccessScope.FINANCE,
            ),
        ),
    )

    assert_employee_access(
        director,
        permission="employee.read",
        target_employee_id=OTHER_EMPLOYEE,
        target_org_unit_id=FIN,
        own_employee_id=None,
        subtree_unit_ids=(),
    )
    with pytest.raises(AuthorizationDenied):
        assert_employee_access(
            accountant,
            permission="absence.read_medical",
            target_employee_id=OTHER_EMPLOYEE,
            target_org_unit_id=FIN,
            own_employee_id=None,
            subtree_unit_ids=(),
        )


def test_route_mismatch_is_rejected() -> None:
    grant = manager_grant()

    with pytest.raises(AuthorizationDenied) as denied:
        assert_separation_of_duties(
            actor_user_id=MANAGER,
            requester_user_id=EMPLOYEE,
            requester_role_codes=("employee",),
            actor_role_codes=grant.role_codes,
            routed_approver_user_id=OTHER,
        )
    assert denied.value.code == "sod_route_mismatch"


def test_self_approval_and_delegate_approval_are_rejected() -> None:
    with pytest.raises(AuthorizationDenied) as denied:
        assert_separation_of_duties(
            actor_user_id=MANAGER,
            requester_user_id=MANAGER,
            requester_role_codes=("manager",),
            actor_role_codes=("manager",),
            routed_approver_user_id=MANAGER,
        )
    assert denied.value.code == "sod_self_approval"

    with pytest.raises(AuthorizationDenied) as delegated:
        assert_separation_of_duties(
            actor_user_id=MANAGER,
            requester_user_id=HR,
            requester_role_codes=("hr",),
            actor_role_codes=("manager",),
            routed_approver_user_id=MANAGER,
            acting_for_user_ids=(HR,),
        )
    assert delegated.value.code == "sod_self_approval"


def test_director_request_requires_owner_and_hr_request_requires_director() -> None:
    with pytest.raises(AuthorizationDenied) as owner_required:
        assert_separation_of_duties(
            actor_user_id=MANAGER,
            requester_user_id=DIRECTOR,
            requester_role_codes=("director",),
            actor_role_codes=("manager",),
            routed_approver_user_id=MANAGER,
        )
    assert owner_required.value.code == "sod_owner_required"

    with pytest.raises(AuthorizationDenied) as route_mismatch:
        assert_separation_of_duties(
            actor_user_id=HR,
            requester_user_id=HR,
            requester_role_codes=("hr",),
            actor_role_codes=("hr",),
            routed_approver_user_id=DIRECTOR,
        )
    assert route_mismatch.value.code == "sod_self_approval"

    with pytest.raises(AuthorizationDenied) as hr_route:
        assert_separation_of_duties(
            actor_user_id=OWNER,
            requester_user_id=HR,
            requester_role_codes=("hr",),
            actor_role_codes=("owner",),
            routed_approver_user_id=DIRECTOR,
        )
    assert hr_route.value.code == "sod_route_mismatch"


def test_manager_own_request_skips_the_requester() -> None:
    route = resolve_approval_route(
        requester_user_id=MANAGER,
        requester_role_codes=("manager",),
        manager=RouteCandidate(
            user_id=MANAGER,
            employee_id=MANAGER_EMPLOYEE,
            role_codes=("manager",),
        ),
        manager_manager=RouteCandidate(
            user_id=DIRECTOR,
            employee_id=None,
            role_codes=("director",),
        ),
        director=RouteCandidate(user_id=DIRECTOR, employee_id=None, role_codes=("director",)),
        owner=RouteCandidate(user_id=OWNER, employee_id=None, role_codes=("owner",)),
    )

    assert route.approver_user_id == DIRECTOR
    assert route.source == "manager_manager"
    assert route.fallback_path == ("manager", "manager_manager")


def test_absent_approver_uses_an_active_delegation() -> None:
    delegate = uuid4()
    route = resolve_approval_route(
        requester_user_id=EMPLOYEE,
        requester_role_codes=("employee",),
        manager=RouteCandidate(
            user_id=MANAGER,
            employee_id=MANAGER_EMPLOYEE,
            role_codes=("manager",),
            is_absent=True,
            delegated_to_user_id=delegate,
        ),
        manager_manager=RouteCandidate(user_id=DIRECTOR, employee_id=None),
        director=RouteCandidate(user_id=DIRECTOR, employee_id=None, role_codes=("director",)),
        owner=RouteCandidate(user_id=OWNER, employee_id=None, role_codes=("owner",)),
    )

    assert route.approver_user_id == delegate
    assert route.source == "delegation"
    assert route.fallback_path == ("manager",)


def test_absent_chain_falls_back_to_director_then_owner() -> None:
    route = resolve_approval_route(
        requester_user_id=EMPLOYEE,
        requester_role_codes=("employee",),
        manager=RouteCandidate(user_id=MANAGER, employee_id=MANAGER_EMPLOYEE, is_absent=True),
        manager_manager=RouteCandidate(user_id=DIRECTOR, employee_id=None, is_absent=True),
        director=RouteCandidate(user_id=DIRECTOR, employee_id=None, is_absent=True),
        owner=RouteCandidate(user_id=OWNER, employee_id=None, role_codes=("owner",)),
    )

    assert route.approver_user_id == OWNER
    assert route.source == "owner"
    assert route.fallback_path == ("manager", "manager_manager", "director")


def test_hr_and_director_requests_route_upward_and_owner_has_no_route() -> None:
    chain = {
        "manager": None,
        "manager_manager": None,
        "director": RouteCandidate(user_id=DIRECTOR, employee_id=None, role_codes=("director",)),
        "owner": RouteCandidate(user_id=OWNER, employee_id=None, role_codes=("owner",)),
    }

    hr_route = resolve_approval_route(
        requester_user_id=HR,
        requester_role_codes=("hr",),
        **chain,  # type: ignore[arg-type]
    )
    assert hr_route.approver_user_id == DIRECTOR
    assert hr_route.source == "director"

    director_route = resolve_approval_route(
        requester_user_id=DIRECTOR,
        requester_role_codes=("director",),
        **chain,  # type: ignore[arg-type]
    )
    assert director_route.approver_user_id == OWNER
    assert director_route.source == "owner"

    with pytest.raises(AuthorizationDenied) as denied:
        resolve_approval_route(
            requester_user_id=OWNER,
            requester_role_codes=("owner",),
            **chain,  # type: ignore[arg-type]
        )
    assert denied.value.code == "approver_unavailable"
    assert denied.value.status == 409


def test_no_available_approver_is_a_conflict_not_an_auto_approval() -> None:
    with pytest.raises(AuthorizationDenied) as denied:
        resolve_approval_route(
            requester_user_id=EMPLOYEE,
            requester_role_codes=("employee",),
            manager=RouteCandidate(user_id=MANAGER, employee_id=MANAGER_EMPLOYEE, is_absent=True),
            manager_manager=None,
            director=None,
            owner=RouteCandidate(user_id=OWNER, employee_id=None, is_absent=True),
        )
    assert denied.value.code == "approver_unavailable"
    assert denied.value.status == 409


def test_agent_scopes_are_derived_from_roles_and_delegation() -> None:
    assert agent_scopes_for_roles(("director",)) == {"employee", "manager", "director"}
    assert agent_scopes_for_roles(("accountant",)) == {"employee", "accountant"}
    assert agent_scopes_for_roles(("director",), delegated_scope="all") == {
        "employee",
        "manager",
        "director",
        "hr",
    }


def test_role_grant_requires_scope_for_subtree() -> None:
    with pytest.raises(InvariantViolation, match="role_grant.scope_id.required"):
        RoleGrant(
            role_code="manager",
            permissions=frozenset({"employee.read"}),
            scope_type=AccessScope.ORG_UNIT_SUBTREE,
        )


def test_agent_token_scopes_intersect_the_role_scopes() -> None:
    grant = AccessGrant(
        user_id=MANAGER,
        employee_id=MANAGER_EMPLOYEE,
        role_codes=("manager",),
        role_grants=(
            RoleGrant(
                role_code="manager",
                permissions=MANAGER_PERMISSIONS,
                scope_type=AccessScope.ORG_UNIT_SUBTREE,
                scope_id=DOCS,
            ),
        ),
        agent_token_scopes=frozenset({"employee"}),
    )

    assert grant.scopes == {"employee"}


def test_unknown_delegation_scope_grants_nothing() -> None:
    assert delegated_permissions("unknown", {"leave.request.decide"}) == frozenset()


def test_target_without_org_unit_is_not_found() -> None:
    with pytest.raises(AuthorizationDenied) as denied:
        assert_employee_access(
            manager_grant(),
            permission="employee.read",
            target_employee_id=OTHER_EMPLOYEE,
            target_org_unit_id=None,
            own_employee_id=MANAGER_EMPLOYEE,
            subtree_unit_ids=(DOCS,),
        )
    assert denied.value.code == "not_found"


def test_owner_request_has_no_route() -> None:
    with pytest.raises(AuthorizationDenied) as denied:
        resolve_approval_route(
            requester_user_id=OWNER,
            requester_role_codes=("owner",),
            manager=None,
            manager_manager=None,
            director=None,
            owner=None,
        )
    assert denied.value.code == "approver_unavailable"
