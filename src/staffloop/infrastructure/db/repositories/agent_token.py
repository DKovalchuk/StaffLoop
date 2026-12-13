"""PostgreSQL repository for scoped agent tokens."""

from __future__ import annotations

from datetime import datetime
from typing import Any, cast
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.engine import CursorResult
from sqlalchemy.orm import Session

from staffloop.application.ports.identity import AgentTokenRepository
from staffloop.domain.identity_access.agent_token import AgentToken, AgentTokenStatus
from staffloop.domain.shared.errors import ConcurrencyConflict
from staffloop.infrastructure.db.mappers.agent_token import to_domain, to_values
from staffloop.infrastructure.db.tables.identity_access import agent_tokens


class SqlAgentTokenRepository(AgentTokenRepository):
    """Explicit selects; one save per optimistic-locked aggregate."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def get(self, token_id: UUID) -> AgentToken | None:
        row = self._session.execute(
            select(agent_tokens).where(agent_tokens.c.id == token_id)
        ).one_or_none()
        return to_domain(row) if row is not None else None

    def list_for_organization(
        self,
        organization_id: UUID,
        *,
        user_id: UUID | None,
        status: str | None,
        now: datetime,
    ) -> list[AgentToken]:
        statement = select(agent_tokens).where(agent_tokens.c.organization_id == organization_id)
        if user_id is not None:
            statement = statement.where(agent_tokens.c.user_id == user_id)
        if status == "active":
            statement = statement.where(
                agent_tokens.c.status == AgentTokenStatus.ACTIVE.value,
                agent_tokens.c.expires_at > now,
            )
        elif status == "expired":
            statement = statement.where(agent_tokens.c.expires_at <= now)
        elif status == "revoked":
            statement = statement.where(agent_tokens.c.status == AgentTokenStatus.REVOKED.value)
        statement = statement.order_by(agent_tokens.c.created_at.desc())
        return [to_domain(row) for row in self._session.execute(statement).all()]

    def list_active_for_user(self, user_id: UUID) -> list[AgentToken]:
        statement = select(agent_tokens).where(
            agent_tokens.c.user_id == user_id,
            agent_tokens.c.status == AgentTokenStatus.ACTIVE.value,
            agent_tokens.c.revoked_at.is_(None),
        )
        return [to_domain(row) for row in self._session.execute(statement).all()]

    def add(self, token: AgentToken, *, now: datetime) -> None:
        self._session.execute(agent_tokens.insert().values(to_values(token, now=now)))
        self._session.flush()

    def save(self, token: AgentToken, *, expected_version: int, now: datetime) -> None:
        result = cast(
            "CursorResult[Any]",
            self._session.execute(
                update(agent_tokens)
                .where(
                    agent_tokens.c.id == token.id,
                    agent_tokens.c.version == expected_version,
                )
                .values(
                    status=token.status.value,
                    last_used_at=token.last_used_at,
                    revoked_at=token.revoked_at,
                    revoked_by_user_id=token.revoked_by_user_id,
                    updated_at=now,
                    version=token.version,
                )
            ),
        )
        if result.rowcount == 0:
            raise ConcurrencyConflict("agent_token.version_mismatch")
        self._session.flush()

    def touch_last_used(self, token_id: UUID, now: datetime) -> None:
        """A non-versioned touch: last use is diagnostic, not a business state change."""
        self._session.execute(
            update(agent_tokens)
            .where(agent_tokens.c.id == token_id)
            .values(last_used_at=now, updated_at=now)
        )
        self._session.flush()
