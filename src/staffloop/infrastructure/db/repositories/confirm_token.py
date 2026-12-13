"""PostgreSQL adapter for agent confirmation tokens."""

from __future__ import annotations

from datetime import datetime
from typing import Any, cast
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.engine import CursorResult
from sqlalchemy.orm import Session

from staffloop.application.agent_tools.ports import ConfirmTokenRepository
from staffloop.domain.identity_access.confirm_token import ConfirmToken
from staffloop.infrastructure.db.tables.platform import agent_confirm_tokens


def _to_domain(row: Any) -> ConfirmToken:
    values = row._mapping
    return ConfirmToken(
        id=values["id"],
        organization_id=values["organization_id"],
        agent_token_id=values["agent_token_id"],
        offer_token_hash=values["offer_token_hash"],
        tool=values["tool"],
        subject_user_id=values["subject_user_id"],
        token_hash=values["token_hash"],
        arguments_hash=values["arguments_hash"],
        preview_hash=values["preview_hash"],
        facts_hash=values["facts_hash"],
        correlation_id=values["correlation_id"],
        consumed_at=values["consumed_at"],
        expires_at=values["expires_at"],
        created_at=values["created_at"],
        version=values["version"],
    )


class SqlConfirmTokenRepository(ConfirmTokenRepository):
    """Explicit inserts and atomic claim/release updates."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def add(self, token: ConfirmToken) -> None:
        self._session.execute(
            agent_confirm_tokens.insert().values(
                id=token.id,
                organization_id=token.organization_id,
                agent_token_id=token.agent_token_id,
                offer_token_hash=token.offer_token_hash,
                tool=token.tool,
                subject_user_id=token.subject_user_id,
                token_hash=token.token_hash,
                arguments_hash=token.arguments_hash,
                preview_hash=token.preview_hash,
                facts_hash=token.facts_hash,
                correlation_id=token.correlation_id,
                consumed_at=token.consumed_at,
                expires_at=token.expires_at,
                created_at=token.created_at,
                version=token.version,
            )
        )
        self._session.flush()

    def get(self, token_id: UUID) -> ConfirmToken | None:
        row = self._session.execute(
            select(agent_confirm_tokens).where(agent_confirm_tokens.c.id == token_id)
        ).one_or_none()
        return _to_domain(row) if row is not None else None

    def find_by_hash(self, token_hash: str) -> ConfirmToken | None:
        row = self._session.execute(
            select(agent_confirm_tokens).where(
                agent_confirm_tokens.c.token_hash == token_hash
            )
        ).one_or_none()
        return _to_domain(row) if row is not None else None

    def claim(self, token_id: UUID, *, now: datetime) -> bool:
        result = cast(
            "CursorResult[Any]",
            self._session.execute(
                update(agent_confirm_tokens)
                .where(
                    agent_confirm_tokens.c.id == token_id,
                    agent_confirm_tokens.c.consumed_at.is_(None),
                )
                .values(
                    consumed_at=now,
                    version=agent_confirm_tokens.c.version + 1,
                )
            ),
        )
        self._session.flush()
        return result.rowcount == 1

    def release(self, token_id: UUID, *, now: datetime) -> None:
        self._session.execute(
            update(agent_confirm_tokens)
            .where(agent_confirm_tokens.c.id == token_id)
            .values(consumed_at=None, version=agent_confirm_tokens.c.version + 1)
        )
        self._session.flush()
