"""Role aggregate: permission catalogue membership and system-role protection."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

import pytest

from staffloop.domain.administration.catalogue import PERMISSION_CODES, PERMISSION_DEFINITIONS
from staffloop.domain.administration.role import (
    Permission,
    Role,
    RoleScopeKind,
)
from staffloop.domain.shared.errors import InvariantViolation

pytestmark = pytest.mark.unit

NOW = datetime(2026, 6, 15, 9, 0, tzinfo=UTC)
ORG = uuid4()


def make_role(**overrides: object) -> Role:
    values: dict[str, object] = {
        "role_id": uuid4(),
        "organization_id": ORG,
        "code": "manager",
        "scope_kind": RoleScopeKind.ORG_UNIT_SUBTREE,
        "rank": 20,
        "is_system": True,
        "permission_codes": {"employee.self.read", "leave.request.decide"},
        "now": NOW,
    }
    values.update(overrides)
    return Role.create(**values)  # type: ignore[arg-type]


def test_create_exposes_permissions_and_scope() -> None:
    role = make_role()
    assert role.scope_kind is RoleScopeKind.ORG_UNIT_SUBTREE
    assert role.permission_codes == {"employee.self.read", "leave.request.decide"}
    assert role.version == 0


def test_role_code_must_be_a_slug() -> None:
    with pytest.raises(InvariantViolation):
        make_role(code="HR Manager")


def test_rank_must_be_non_negative() -> None:
    with pytest.raises(InvariantViolation):
        make_role(rank=-1)


def test_permission_code_must_be_well_formed() -> None:
    with pytest.raises(InvariantViolation):
        make_role(permission_codes={"not-a-permission"})


def test_grant_is_idempotent_and_emits_one_update() -> None:
    role = make_role(permission_codes=set())

    assert role.grant_permission("leave.request.read_team", now=NOW) is True
    assert role.grant_permission("leave.request.read_team", now=NOW) is False

    assert role.version == 1
    assert [event.event_type for event in role.pull_events()] == ["role.updated"]


def test_revoke_removes_permission_and_emits_one_update() -> None:
    role = make_role()
    role.pull_events()

    assert role.revoke_permission("leave.request.decide", now=NOW) is True
    assert role.revoke_permission("leave.request.decide", now=NOW) is False

    assert "leave.request.decide" not in role.permission_codes
    assert role.version == 1
    assert [event.event_type for event in role.pull_events()] == ["role.updated"]


def test_system_role_cannot_be_deleted() -> None:
    with pytest.raises(InvariantViolation):
        make_role().assert_deletable()


def test_custom_role_can_be_deleted() -> None:
    role = make_role(is_system=False)
    role.assert_deletable()
    assert role.is_system is False


def test_permission_parses_resource_and_action() -> None:
    permission = Permission.from_code("leave.request.decide")
    assert permission.code == "leave.request.decide"
    assert permission.resource == "leave"
    assert permission.action == "request.decide"
    assert permission.is_system


def test_permission_rejects_a_code_without_a_qualifier() -> None:
    with pytest.raises(InvariantViolation):
        Permission.from_code("employee")


def test_permission_resource_must_match_the_code_prefix() -> None:
    with pytest.raises(InvariantViolation):
        Permission(code="leave.request.decide", resource="hiring", action="request.decide")


def test_permission_catalogue_is_complete_and_unique() -> None:
    assert len(PERMISSION_DEFINITIONS) == 40
    assert len(PERMISSION_CODES) == 40
    assert {"employee.self.read", "leave.request.decide", "admin.role.manage"} <= PERMISSION_CODES


def test_unknown_permission_is_rejected_on_create_and_grant() -> None:
    with pytest.raises(InvariantViolation):
        make_role(permission_codes={"leave.request.fly"})

    role = make_role(permission_codes=set())
    with pytest.raises(InvariantViolation):
        role.grant_permission("leave.request.fly", now=NOW)
    assert role.permission_codes == set()
    assert role.version == 0


def test_grant_rejects_a_naive_instant_before_mutation() -> None:
    role = make_role(permission_codes=set())
    with pytest.raises(InvariantViolation):
        role.grant_permission("leave.request.decide", now=datetime(2026, 6, 15, 9, 0))
    assert role.permission_codes == set()
    assert role.version == 0
