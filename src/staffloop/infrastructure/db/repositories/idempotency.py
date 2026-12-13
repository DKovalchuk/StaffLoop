"""PostgreSQL implementation of the exactly-once mutation guard."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime, timedelta
from typing import Any, cast
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.engine import CursorResult
from sqlalchemy.orm import Session

from staffloop.application.ports.platform import IdempotencyConflict, IdempotencyRecord
from staffloop.infrastructure.db.tables.platform import idempotency_keys

_PRINCIPAL = "user"


class SqlIdempotencyStore:
    """Claim, replay, and complete an idempotency key inside the use-case transaction."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def begin(
        self,
        *,
        organization_id: UUID,
        principal_id: UUID,
        method: str,
        path: str,
        key: str,
        request_hash: str,
        now: datetime,
        ttl: timedelta,
    ) -> IdempotencyRecord | None:
        existing = self._get(principal_id, key)
        if existing is not None:
            return self._claim_existing(existing, request_hash, now, method, path, ttl)
        result = cast(
            "CursorResult[Any]",
            self._session.execute(
                pg_insert(idempotency_keys)
                .values(
                    organization_id=organization_id,
                    principal_type=_PRINCIPAL,
                    principal_id=principal_id,
                    method=method,
                    path=path,
                    idempotency_key=key,
                    request_hash=request_hash,
                    state="in_progress",
                    expires_at=now + ttl,
                    created_at=now,
                    updated_at=now,
                )
                .on_conflict_do_nothing(
                    index_elements=["principal_type", "principal_id", "idempotency_key"]
                )
            ),
        )
        if result.rowcount == 0:
            existing = self._get(principal_id, key)
            if existing is None:  # pragma: no cover - unique conflict without a visible row
                raise IdempotencyConflict("idempotency_in_progress")
            return self._claim_existing(existing, request_hash, now, method, path, ttl)
        self._session.flush()
        return None

    def complete(
        self,
        *,
        principal_id: UUID,
        key: str,
        response_status: int,
        response_body: Mapping[str, Any],
        now: datetime,
    ) -> None:
        result = cast(
            "CursorResult[Any]",
            self._session.execute(
                update(idempotency_keys)
                .where(
                    idempotency_keys.c.principal_type == _PRINCIPAL,
                    idempotency_keys.c.principal_id == principal_id,
                    idempotency_keys.c.idempotency_key == key,
                    idempotency_keys.c.state == "in_progress",
                )
                .values(
                    state="completed",
                    response_status=response_status,
                    response_body=dict(response_body),
                    updated_at=now,
                    version=idempotency_keys.c.version + 1,
                )
            ),
        )
        if result.rowcount == 0:
            raise IdempotencyConflict("idempotency_in_progress")
        self._session.flush()

    def find_completed(self, *, principal_id: UUID, key: str) -> IdempotencyRecord | None:
        row = self._get(principal_id, key)
        if row is None or row.state != "completed":
            return None
        return IdempotencyRecord(
            state="completed",
            response_status=row.response_status,
            response_body=row.response_body,
        )

    def _get(self, principal_id: UUID, key: str) -> Any:
        return self._session.execute(
            select(idempotency_keys).where(
                idempotency_keys.c.principal_type == _PRINCIPAL,
                idempotency_keys.c.principal_id == principal_id,
                idempotency_keys.c.idempotency_key == key,
            )
        ).one_or_none()

    def _claim_existing(
        self,
        row: Any,
        request_hash: str,
        now: datetime,
        method: str,
        path: str,
        ttl: timedelta,
    ) -> IdempotencyRecord | None:
        if row.expires_at <= now:
            self._session.execute(
                update(idempotency_keys)
                .where(idempotency_keys.c.id == row.id)
                .values(
                    state="in_progress",
                    request_hash=request_hash,
                    method=method,
                    path=path,
                    response_status=None,
                    response_body=None,
                    locked_until=None,
                    expires_at=now + ttl,
                    updated_at=now,
                    version=idempotency_keys.c.version + 1,
                )
            )
            self._session.flush()
            return None
        if row.request_hash != request_hash:
            raise IdempotencyConflict("idempotency_key_reused")
        if row.state == "completed":
            return IdempotencyRecord(
                state="completed",
                response_status=row.response_status,
                response_body=row.response_body,
            )
        raise IdempotencyConflict("idempotency_in_progress")
