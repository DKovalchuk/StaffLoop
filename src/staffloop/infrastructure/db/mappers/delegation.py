"""Explicit mapper for the DelegationRule aggregate."""

from __future__ import annotations

from typing import Any

from staffloop.domain.identity_access.delegation import (
    DelegationReason,
    DelegationRule,
    DelegationScope,
)


def delegation_to_domain(row: Any) -> DelegationRule:
    return DelegationRule.reconstitute(
        id=row.id,
        version=row.version,
        organization_id=row.organization_id,
        delegator_user_id=row.delegator_user_id,
        delegate_user_id=row.delegate_user_id,
        scope=DelegationScope(row.scope),
        reason_code=DelegationReason(row.reason_code),
        reason=row.reason,
        starts_at=row.starts_at,
        ends_at=row.ends_at,
        is_active=row.is_active,
        revoked_at=row.revoked_at,
        created_by_user_id=row.created_by_user_id,
    )


def delegation_to_row(rule: DelegationRule) -> dict[str, Any]:
    return {
        "id": rule.id,
        "organization_id": rule.organization_id,
        "delegator_user_id": rule.delegator_user_id,
        "delegate_user_id": rule.delegate_user_id,
        "scope": rule.scope.value,
        "reason_code": rule.reason_code.value,
        "reason": rule.reason,
        "starts_at": rule.starts_at,
        "ends_at": rule.ends_at,
        "is_active": rule.is_active,
        "revoked_at": rule.revoked_at,
        "created_by_user_id": rule.created_by_user_id,
        "version": rule.version,
    }
