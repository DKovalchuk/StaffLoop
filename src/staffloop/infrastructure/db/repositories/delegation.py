"""SQLAlchemy repository for delegation rules."""

from __future__ import annotations

from typing import Any, cast
from uuid import UUID

from sqlalchemy import func, insert, select, update
from sqlalchemy.engine import CursorResult
from sqlalchemy.orm import Session

from staffloop.domain.identity_access.delegation import DelegationRule
from staffloop.domain.shared.errors import ConcurrencyConflict
from staffloop.infrastructure.db.mappers.delegation import delegation_to_domain, delegation_to_row
from staffloop.infrastructure.db.tables.identity_access import delegation_rules


class SqlDelegationRepository:
    """Load and save delegation rules with optimistic locking."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def get(self, delegation_id: UUID) -> DelegationRule | None:
        row = self._session.execute(
            select(delegation_rules).where(delegation_rules.c.id == delegation_id)
        ).one_or_none()
        return delegation_to_domain(row) if row is not None else None

    def list_for_delegate(self, delegate_user_id: UUID) -> list[DelegationRule]:
        rows = self._session.execute(
            select(delegation_rules)
            .where(delegation_rules.c.delegate_user_id == delegate_user_id)
            .order_by(delegation_rules.c.starts_at, delegation_rules.c.id)
        ).all()
        return [delegation_to_domain(row) for row in rows]

    def list_for_delegator(self, delegator_user_id: UUID) -> list[DelegationRule]:
        rows = self._session.execute(
            select(delegation_rules)
            .where(delegation_rules.c.delegator_user_id == delegator_user_id)
            .order_by(delegation_rules.c.starts_at, delegation_rules.c.id)
        ).all()
        return [delegation_to_domain(row) for row in rows]

    def add(self, rule: DelegationRule) -> None:
        self._session.execute(insert(delegation_rules).values(**delegation_to_row(rule)))
        self._session.flush()

    def save(self, rule: DelegationRule, *, expected_version: int) -> None:
        result = cast(
            "CursorResult[Any]",
            self._session.execute(
                update(delegation_rules)
                .where(
                    delegation_rules.c.id == rule.id,
                    delegation_rules.c.version == expected_version,
                )
                .values(**delegation_to_row(rule), updated_at=func.now())
            ),
        )
        if result.rowcount == 0:
            raise ConcurrencyConflict(
                "delegation.version.stale",
                details={"delegation_id": str(rule.id), "expected": expected_version},
            )
        self._session.flush()
