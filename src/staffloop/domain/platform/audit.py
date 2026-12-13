"""Append-only audit chain.

The audit trail is the evidence that every state change happened with a known actor. Entries
are linked by hash: ``entry_hash = sha256(prev_hash + canonical_json(hash_payload))``.
The canonical form is compact JSON with sorted keys and no ASCII escaping, so the same
record always produces the same hash.

This module is pure: it computes and verifies hashes. Storage and locking live in the
infrastructure adapter.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any, Literal
from uuid import UUID, uuid4

from staffloop.domain.shared.errors import InvariantViolation

ActorType = Literal["user", "agent", "system"]

GENESIS_PREV_HASH = "0" * 64
_HASH = re.compile(r"^[0-9a-f]{64}$")


def _json_default(value: object) -> str:
    if isinstance(value, UUID):
        return str(value)
    if isinstance(value, datetime):
        return _iso_instant(value)
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, Decimal):
        return str(value)
    raise TypeError(f"value of type {type(value).__name__} is not canonical JSON")


def _iso_instant(value: datetime) -> str:
    if value.tzinfo is None:
        raise ValueError("naive datetime cannot be hashed")
    return value.astimezone(UTC).isoformat(timespec="microseconds")


def canonical_json(payload: Mapping[str, Any]) -> str:
    """Serialize a payload deterministically for hashing."""
    return json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        default=_json_default,
    )


def _require_hash(value: str, field: str) -> None:
    if not _HASH.match(value):
        raise InvariantViolation(
            "audit.hash.invalid",
            details={"field": field},
        )


@dataclass(frozen=True, slots=True, kw_only=True)
class AuditRecord:
    """What happened, before the chain links it to the previous entry."""

    id: UUID = field(default_factory=uuid4)
    organization_id: UUID
    action: str
    entity_type: str
    actor_type: ActorType
    occurred_at: datetime
    entity_id: UUID | None = None
    actor_user_id: UUID | None = None
    agent_token_id: UUID | None = None
    before_state: Mapping[str, Any] | None = None
    after_state: Mapping[str, Any] | None = None
    request_id: str | None = None
    correlation_id: UUID | None = None
    trace_id: str | None = None
    actor_role: str | None = None
    on_behalf_of_user_id: UUID | None = None
    delegation_id: UUID | None = None
    outcome: Literal["success", "denied", "error"] = "success"
    error_code: str | None = None

    def __post_init__(self) -> None:
        if not self.action:
            raise InvariantViolation("audit.action.empty")
        if not self.entity_type:
            raise InvariantViolation("audit.entity_type.empty")
        if self.actor_type not in {"user", "agent", "system"}:
            raise InvariantViolation(
                "audit.actor_type.invalid",
                details={"actor_type": self.actor_type},
            )
        if self.occurred_at.tzinfo is None:
            raise InvariantViolation("audit.occurred_at.naive")
        if self.outcome not in {"success", "denied", "error"}:
            raise InvariantViolation(
                "audit.outcome.invalid",
                details={"outcome": self.outcome},
            )

    def hash_payload(self) -> dict[str, Any]:
        """The exact dict that is hashed and stored as ``hash_payload``.

        Fields introduced after the original chain are included only when they carry a
        non-default value. Pre-T03 entries therefore keep verifying after migration 0003:
        their canonical payload is unchanged, and a success without actor context hashes
        exactly as before.
        """
        actor: dict[str, Any] = {
            "type": self.actor_type,
            "user_id": str(self.actor_user_id) if self.actor_user_id else None,
            "agent_token_id": str(self.agent_token_id) if self.agent_token_id else None,
        }
        if self.actor_role:
            actor["role"] = self.actor_role
        if self.on_behalf_of_user_id is not None:
            actor["on_behalf_of_user_id"] = str(self.on_behalf_of_user_id)
        if self.delegation_id is not None:
            actor["delegation_id"] = str(self.delegation_id)
        payload: dict[str, Any] = {
            "organization_id": str(self.organization_id),
            "action": self.action,
            "entity": {
                "type": self.entity_type,
                "id": str(self.entity_id) if self.entity_id else None,
            },
            "actor": actor,
            "before_state": self.before_state,
            "after_state": self.after_state,
            "request_id": self.request_id,
            "trace_id": self.trace_id,
            "occurred_at": _iso_instant(self.occurred_at),
        }
        if self.outcome != "success":
            payload["outcome"] = self.outcome
        if self.error_code is not None:
            payload["error_code"] = self.error_code
        return payload

    def compute_hash(self, prev_hash: str) -> str:
        _require_hash(prev_hash, "prev_hash")
        material = prev_hash + canonical_json(self.hash_payload())
        return hashlib.sha256(material.encode("utf-8")).hexdigest()


@dataclass(frozen=True, slots=True, kw_only=True)
class AuditEntry:
    """A record linked into the chain."""

    record: AuditRecord
    chain_seq: int
    prev_hash: str
    entry_hash: str

    def __post_init__(self) -> None:
        if self.chain_seq < 1:
            raise InvariantViolation(
                "audit.chain_seq.invalid",
                details={"chain_seq": self.chain_seq},
            )
        _require_hash(self.prev_hash, "prev_hash")
        _require_hash(self.entry_hash, "entry_hash")

    def verify(self) -> bool:
        """True when the stored hash matches the record and the previous hash."""
        return self.entry_hash == self.record.compute_hash(self.prev_hash)

    @classmethod
    def seal(
        cls,
        record: AuditRecord,
        *,
        chain_seq: int,
        prev_hash: str,
        entry_hash: str | None = None,
    ) -> AuditEntry:
        expected = record.compute_hash(prev_hash)
        if entry_hash is not None and entry_hash != expected:
            raise InvariantViolation("audit.hash.mismatch")
        return cls(
            record=record,
            chain_seq=chain_seq,
            prev_hash=prev_hash,
            entry_hash=expected,
        )


@dataclass(frozen=True, slots=True)
class ChainVerification:
    """Result of verifying a contiguous audit chain."""

    ok: bool
    checked: int
    first_broken_seq: int | None = None
    reason: str | None = None


def verify_chain(entries: Sequence[AuditEntry]) -> ChainVerification:
    """Verify sequence continuity, previous-hash links, and entry hashes."""
    if not entries:
        return ChainVerification(ok=True, checked=0)

    expected_seq = 1
    expected_prev = GENESIS_PREV_HASH
    for entry in entries:
        if entry.chain_seq != expected_seq:
            return ChainVerification(
                ok=False,
                checked=expected_seq - 1,
                first_broken_seq=entry.chain_seq,
                reason="chain.sequence_gap",
            )
        if entry.prev_hash != expected_prev:
            return ChainVerification(
                ok=False,
                checked=entry.chain_seq - 1,
                first_broken_seq=entry.chain_seq,
                reason="chain.prev_hash_mismatch",
            )
        if not entry.verify():
            return ChainVerification(
                ok=False,
                checked=entry.chain_seq - 1,
                first_broken_seq=entry.chain_seq,
                reason="chain.entry_hash_mismatch",
            )
        expected_seq += 1
        expected_prev = entry.entry_hash

    return ChainVerification(ok=True, checked=len(entries))
