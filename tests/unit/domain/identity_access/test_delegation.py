"""Delegation aggregate: windows, scopes, revocation and audit events (AC-06)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest

from staffloop.domain.identity_access.delegation import (
    DelegationReason,
    DelegationRule,
    DelegationScope,
)
from staffloop.domain.shared.errors import InvariantViolation

pytestmark = pytest.mark.unit

ORG = UUID("21000000-0000-4000-8000-000000000001")
HR = UUID("21000000-0000-4000-8000-000000000002")
DIRECTOR = UUID("21000000-0000-4000-8000-000000000003")
OWNER = UUID("21000000-0000-4000-8000-000000000004")
START = datetime(2026, 4, 1, 21, 0, tzinfo=UTC)
END = datetime(2026, 8, 5, 21, 0, tzinfo=UTC)


def make_rule(**overrides: object) -> DelegationRule:
    values: dict[str, object] = {
        "id": uuid4(),
        "organization_id": ORG,
        "delegator_user_id": HR,
        "delegate_user_id": DIRECTOR,
        "scope": DelegationScope.ALL,
        "reason_code": DelegationReason.MATERNITY_LEAVE,
        "starts_at": START,
        "ends_at": END,
        "is_active": True,
        "created_by_user_id": OWNER,
        "reason": "HR maternity delegation",
    }
    values.update(overrides)
    return DelegationRule(**values)  # type: ignore[arg-type]


def test_window_is_half_open_and_requires_active_delegate() -> None:
    rule = make_rule()

    assert not rule.is_valid_at(START - timedelta(seconds=1), delegate_active=True)
    assert rule.is_valid_at(START, delegate_active=True)
    assert rule.is_valid_at(END - timedelta(seconds=1), delegate_active=True)
    assert not rule.is_valid_at(END, delegate_active=True)
    assert not rule.is_valid_at(START, delegate_active=False)


def test_a_user_cannot_delegate_to_self() -> None:
    with pytest.raises(InvariantViolation, match="delegation.users.same"):
        make_rule(delegate_user_id=HR)


def test_window_must_be_positive_and_aware() -> None:
    with pytest.raises(InvariantViolation, match="delegation.window.invalid"):
        make_rule(ends_at=START)
    with pytest.raises(InvariantViolation, match="delegation.starts_at.naive"):
        make_rule(starts_at=START.replace(tzinfo=None))


def test_scope_and_reason_are_canonical_vocabularies() -> None:
    with pytest.raises(InvariantViolation, match="delegation.scope.invalid"):
        make_rule(scope="everything")
    with pytest.raises(InvariantViolation, match="delegation.reason.invalid"):
        make_rule(reason_code="holiday")


def test_create_records_the_created_event() -> None:
    rule = DelegationRule.create(
        delegation_id=uuid4(),
        organization_id=ORG,
        delegator_user_id=HR,
        delegate_user_id=DIRECTOR,
        scope=DelegationScope.ALL,
        reason_code=DelegationReason.MATERNITY_LEAVE,
        starts_at=START,
        ends_at=END,
        created_by_user_id=OWNER,
        now=START - timedelta(hours=1),
    )

    events = rule.pull_events()
    assert [event.event_type for event in events] == ["delegation.created"]
    assert events[0].aggregate_id == rule.id
    assert events[0].payload["scope"] == "all"


def test_revoke_is_idempotent_and_keeps_the_first_instant() -> None:
    rule = make_rule()
    first = START + timedelta(days=1)
    second = START + timedelta(days=2)

    rule.revoke(at=first)
    rule.revoke(at=second)

    assert rule.revoked_at == first
    assert not rule.is_valid_at(first + timedelta(hours=1), delegate_active=True)
    assert [event.event_type for event in rule.pull_events()] == ["delegation.revoked"]


def test_inactive_rule_is_never_valid() -> None:
    rule = make_rule(is_active=False)
    assert not rule.is_valid_at(START, delegate_active=True)


def test_naive_end_revocation_and_revoke_boundaries_are_rejected() -> None:
    with pytest.raises(InvariantViolation, match="delegation.ends_at.naive"):
        make_rule(ends_at=END.replace(tzinfo=None))
    with pytest.raises(InvariantViolation, match="delegation.revoked_at.naive"):
        make_rule(revoked_at=START.replace(tzinfo=None))
    with pytest.raises(InvariantViolation, match="delegation.revoked_at.before_start"):
        make_rule(revoked_at=START - timedelta(seconds=1))

    rule = make_rule()
    with pytest.raises(InvariantViolation, match="delegation.revoke.before_start"):
        rule.revoke(at=START - timedelta(seconds=1))
