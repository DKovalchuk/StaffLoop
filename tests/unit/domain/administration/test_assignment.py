"""UserRoleAssignment: scope rules, validity window, revocation."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from staffloop.domain.administration.assignment import AssignmentScope, UserRoleAssignment
from staffloop.domain.shared.errors import InvariantViolation

pytestmark = pytest.mark.unit

NOW = datetime(2026, 6, 15, 9, 0, tzinfo=UTC)


def make_assignment(**overrides: object) -> UserRoleAssignment:
    values: dict[str, object] = {
        "assignment_id": uuid4(),
        "user_id": uuid4(),
        "role_id": uuid4(),
        "scope_type": AssignmentScope.SELF,
        "valid_from": NOW,
    }
    values.update(overrides)
    return UserRoleAssignment.grant(**values)  # type: ignore[arg-type]


def test_self_assignment_is_active_and_has_no_scope_id() -> None:
    assignment = make_assignment()
    assert assignment.is_active_at(NOW + timedelta(days=1))
    assert assignment.scope_id is None


def test_company_assignment_is_active_and_has_no_scope_id() -> None:
    assignment = make_assignment(scope_type=AssignmentScope.COMPANY)
    assert assignment.is_active_at(NOW)
    assert assignment.scope_id is None


def test_naive_instants_are_rejected() -> None:
    assignment = make_assignment()
    with pytest.raises(InvariantViolation):
        assignment.is_active_at(datetime(2026, 6, 15, 9, 0))
    with pytest.raises(InvariantViolation):
        assignment.revoke(at=datetime(2026, 6, 15, 9, 0))


def test_assignment_is_inactive_after_valid_to() -> None:
    assignment = make_assignment(
        valid_to=NOW + timedelta(days=10),
    )
    assert assignment.is_active_at(NOW + timedelta(days=9))
    assert not assignment.is_active_at(NOW + timedelta(days=10))


def test_org_unit_scope_requires_a_scope_id() -> None:
    with pytest.raises(InvariantViolation):
        make_assignment(scope_type=AssignmentScope.ORG_UNIT)

    unit = uuid4()
    assignment = make_assignment(scope_type=AssignmentScope.ORG_UNIT, scope_id=unit)
    assert assignment.scope_id == unit


def test_non_org_unit_scope_rejects_a_scope_id() -> None:
    with pytest.raises(InvariantViolation):
        make_assignment(scope_id=uuid4())


def test_validity_window_must_be_ordered() -> None:
    with pytest.raises(InvariantViolation):
        make_assignment(valid_to=NOW)


def test_revoke_closes_the_window_and_is_idempotent() -> None:
    assignment = make_assignment()
    at = NOW + timedelta(days=5)

    assignment.revoke(at=at)
    assignment.revoke(at=at + timedelta(days=1))

    assert assignment.valid_to == at
    assert not assignment.is_active_at(at)
    assert assignment.version == 1


def test_revoke_before_or_at_start_is_rejected() -> None:
    assignment = make_assignment()
    with pytest.raises(InvariantViolation):
        assignment.revoke(at=NOW - timedelta(seconds=1))
    with pytest.raises(InvariantViolation):
        assignment.revoke(at=NOW)


def test_assignment_for_a_future_window_is_not_active_yet() -> None:
    assignment = make_assignment(valid_from=NOW + timedelta(days=1))
    assert not assignment.is_active_at(NOW)
    assert assignment.is_active_at(NOW + timedelta(days=1))
