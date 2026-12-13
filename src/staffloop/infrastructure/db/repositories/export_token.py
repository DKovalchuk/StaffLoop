"""PostgreSQL adapter for one-time payroll download tokens."""

from __future__ import annotations

from datetime import datetime
from typing import Any, cast
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.engine import CursorResult
from sqlalchemy.orm import Session

from staffloop.application.agent_tools.ports import ExportTokenRepository
from staffloop.domain.documents_notifications.payroll import ExportKind
from staffloop.domain.identity_access.export_token import ExportToken
from staffloop.infrastructure.db.tables.platform import export_tokens


def _to_domain(row: Any) -> ExportToken:
    values = row._mapping
    return ExportToken(
        id=values["id"],
        organization_id=values["organization_id"],
        agent_token_id=values["agent_token_id"],
        user_id=values["user_id"],
        period_month=values["period_month"],
        export_kind=ExportKind(values["export_kind"]),
        token_hash=values["token_hash"],
        consumed_at=values["consumed_at"],
        expires_at=values["expires_at"],
        created_at=values["created_at"],
        version=values["version"],
    )


class SqlExportTokenRepository(ExportTokenRepository):
    """Explicit inserts and an atomic, version-checked claim."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def add(self, token: ExportToken) -> None:
        self._session.execute(
            export_tokens.insert().values(
                id=token.id,
                organization_id=token.organization_id,
                agent_token_id=token.agent_token_id,
                user_id=token.user_id,
                period_month=token.period_month,
                export_kind=token.export_kind.value,
                token_hash=token.token_hash,
                expires_at=token.expires_at,
                consumed_at=token.consumed_at,
                created_at=token.created_at,
                version=token.version,
            )
        )
        self._session.flush()

    def find_by_hash(self, token_hash: str) -> ExportToken | None:
        row = self._session.execute(
            select(export_tokens).where(export_tokens.c.token_hash == token_hash)
        ).one_or_none()
        return _to_domain(row) if row is not None else None

    def claim(self, token_id: UUID, *, expected_version: int, now: datetime) -> bool:
        result = cast(
            "CursorResult[Any]",
            self._session.execute(
                update(export_tokens)
                .where(
                    export_tokens.c.id == token_id,
                    export_tokens.c.consumed_at.is_(None),
                    export_tokens.c.version == expected_version,
                )
                .values(
                    consumed_at=now,
                    version=export_tokens.c.version + 1,
                )
            ),
        )
        self._session.flush()
        return result.rowcount == 1
