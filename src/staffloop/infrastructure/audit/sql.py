"""SQLAlchemy adapter for the append-only audit chain."""

from __future__ import annotations

from typing import Any

from sqlalchemy import Row, insert, select, text
from sqlalchemy.orm import Session

from staffloop.application.ports.platform import AuditLog
from staffloop.domain.platform.audit import (
    GENESIS_PREV_HASH,
    AuditEntry,
    AuditRecord,
    ChainVerification,
    verify_chain,
)
from staffloop.infrastructure.db.tables.platform import audit_logs

# Serializes chain appends across concurrent transactions without locking rows.
_CHAIN_LOCK = "SELECT pg_advisory_xact_lock(hashtext(:key))"


class SqlAuditLog(AuditLog):
    """Audit trail stored in PostgreSQL with an advisory transaction lock."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def append(self, record: AuditRecord) -> AuditEntry:
        self._session.execute(text(_CHAIN_LOCK), {"key": "staffloop.audit_logs"})
        prev_hash = (
            self._session.execute(
                select(audit_logs.c.entry_hash).order_by(audit_logs.c.chain_seq.desc()).limit(1)
            ).scalar_one_or_none()
            or GENESIS_PREV_HASH
        )
        entry_hash = record.compute_hash(prev_hash)
        chain_seq: int = self._session.execute(
            insert(audit_logs)
            .values(
                id=record.id,
                organization_id=record.organization_id,
                actor_user_id=record.actor_user_id,
                actor_type=record.actor_type,
                agent_token_id=record.agent_token_id,
                actor_role=record.actor_role,
                on_behalf_of_user_id=record.on_behalf_of_user_id,
                delegation_id=record.delegation_id,
                action=record.action,
                entity_type=record.entity_type,
                entity_id=record.entity_id,
                before_state=record.before_state,
                after_state=record.after_state,
                outcome=record.outcome,
                error_code=record.error_code,
                hash_payload=record.hash_payload(),
                prev_hash=prev_hash,
                entry_hash=entry_hash,
                request_id=record.request_id,
                correlation_id=record.correlation_id,
                trace_id=record.trace_id,
                occurred_at=record.occurred_at,
            )
            .returning(audit_logs.c.chain_seq)
        ).scalar_one()
        return AuditEntry.seal(
            record,
            chain_seq=chain_seq,
            prev_hash=prev_hash,
            entry_hash=entry_hash,
        )

    def read_all(self) -> tuple[AuditEntry, ...]:
        rows = self._session.execute(select(audit_logs).order_by(audit_logs.c.chain_seq)).all()
        return tuple(_to_entry(row) for row in rows)

    def verify(self) -> ChainVerification:
        return verify_chain(self.read_all())


def _to_entry(row: Row[Any]) -> AuditEntry:
    values = row._mapping
    record = AuditRecord(
        id=values["id"],
        organization_id=values["organization_id"],
        action=values["action"],
        entity_type=values["entity_type"],
        actor_type=values["actor_type"],
        occurred_at=values["occurred_at"],
        entity_id=values["entity_id"],
        actor_user_id=values["actor_user_id"],
        agent_token_id=values["agent_token_id"],
        before_state=values["before_state"],
        after_state=values["after_state"],
        request_id=values["request_id"],
        correlation_id=values["correlation_id"],
        trace_id=values["trace_id"],
        actor_role=values["actor_role"],
        on_behalf_of_user_id=values["on_behalf_of_user_id"],
        delegation_id=values["delegation_id"],
        outcome=values["outcome"],
        error_code=values["error_code"],
    )
    return AuditEntry(
        record=record,
        chain_seq=values["chain_seq"],
        prev_hash=values["prev_hash"],
        entry_hash=values["entry_hash"],
    )
