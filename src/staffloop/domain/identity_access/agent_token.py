"""Scoped agent credentials.

A token has the documented form ``sl_agent_<token_id>.<secret>``. The database stores only
``sha256(secret)``; the raw value is returned once at issue time. The domain never reads the
clock, never hashes a raw secret into persistence on its own and never chooses a scope set:
the application layer validates the operator's intent and passes the values in.

SPEC/12_AGENT_TOOLS.yaml `token_model` and SPEC/13_RBAC_MATRIX.md §4/§10 own the scope model;
SPEC/20_TRACING.md owns the correlation fields used by the audit layer.
"""

from __future__ import annotations

import hashlib
import hmac
import re
import secrets
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from uuid import UUID

from staffloop.domain.shared.entity import AggregateRoot
from staffloop.domain.shared.errors import InvalidTransition, InvariantViolation
from staffloop.domain.shared.events import DomainEvent
from staffloop.domain.shared.ids import new_id

AGENT_TOKEN_PREFIX = "sl_agent_"
AGENT_SCOPES: frozenset[str] = frozenset(
    {
        "employee",
        "manager",
        "director",
        "hr",
        "interviewer",
        "candidate_token",
        "accountant",
        "task_owner",
    }
)
_SECRET = re.compile(r"^[A-Za-z0-9_-]{43}$")
_SHA256_HEX = re.compile(r"^[0-9a-f]{64}$")


class AgentTokenStatus(StrEnum):
    """Lifecycle of an agent credential."""

    ACTIVE = "active"
    REVOKED = "revoked"
    EXPIRED = "expired"


@dataclass(frozen=True, slots=True)
class IssuedAgentToken:
    """The one-time raw token and the values that may be persisted."""

    raw: str = field(repr=False)
    token_id: UUID
    token_prefix: str
    token_hash: str


def secret_hash(secret: str) -> str:
    """Return the SHA-256 hex digest of a token secret."""
    return hashlib.sha256(secret.encode("utf-8")).hexdigest()


def issue_agent_token(token_id: UUID, *, secret: str | None = None) -> IssuedAgentToken:
    """Create a token value; only ``token_hash`` is persisted."""
    chosen = secret if secret is not None else secrets.token_urlsafe(32)
    if not _SECRET.match(chosen):
        raise InvariantViolation("agent_token.secret.invalid")
    raw = f"{AGENT_TOKEN_PREFIX}{token_id}.{chosen}"
    return IssuedAgentToken(
        raw=raw,
        token_id=token_id,
        token_prefix=f"{AGENT_TOKEN_PREFIX}{token_id}",
        token_hash=secret_hash(chosen),
    )


def parse_agent_token(raw: str) -> tuple[UUID, str]:
    """Split a raw token into its identifier and secret, or reject the format."""
    if not isinstance(raw, str):
        raise InvariantViolation("agent_token.format.invalid")
    prefix, separator, secret = raw.partition(".")
    if not separator or not prefix.startswith(AGENT_TOKEN_PREFIX):
        raise InvariantViolation("agent_token.format.invalid")
    identifier = prefix[len(AGENT_TOKEN_PREFIX) :]
    try:
        token_id = UUID(identifier)
    except (ValueError, AttributeError) as error:
        raise InvariantViolation("agent_token.format.invalid") from error
    if not _SECRET.match(secret):
        raise InvariantViolation("agent_token.format.invalid")
    return token_id, secret


def verify_agent_token(raw: str, token_hash: str) -> bool:
    """Constant-time check of a raw token against the stored SHA-256 hash."""
    if not _SHA256_HEX.match(token_hash):
        raise InvariantViolation("agent_token.token_hash.invalid")
    _, secret = parse_agent_token(raw)
    return hmac.compare_digest(secret_hash(secret), token_hash)


@dataclass(eq=False, kw_only=True)
class AgentToken(AggregateRoot[UUID]):
    """One scoped credential; revocation is terminal."""

    organization_id: UUID
    user_id: UUID
    name: str
    token_prefix: str
    token_hash: str = field(repr=False)
    scopes: frozenset[str]
    status: AgentTokenStatus
    created_at: datetime
    expires_at: datetime
    last_used_at: datetime | None = None
    revoked_at: datetime | None = None
    revoked_by_user_id: UUID | None = None

    def __post_init__(self) -> None:
        if not self.name.strip():
            raise InvariantViolation("agent_token.name.empty")
        if len(self.name) > 100:
            raise InvariantViolation("agent_token.name.too_long")
        expected_prefix = f"{AGENT_TOKEN_PREFIX}{self.id}"
        if self.token_prefix != expected_prefix:
            raise InvariantViolation("agent_token.prefix.mismatch")
        if not _SHA256_HEX.match(self.token_hash):
            raise InvariantViolation("agent_token.token_hash.invalid")
        if not self.scopes:
            raise InvariantViolation("agent_token.scopes.empty")
        unknown = self.scopes - AGENT_SCOPES
        if unknown:
            raise InvariantViolation(
                "agent_token.scopes.unknown",
                details={"scopes": sorted(unknown)},
            )
        if self.status not in {
            AgentTokenStatus.ACTIVE,
            AgentTokenStatus.REVOKED,
            AgentTokenStatus.EXPIRED,
        }:
            raise InvariantViolation("agent_token.status.invalid")
        for field_name, value in (
            ("created_at", self.created_at),
            ("expires_at", self.expires_at),
        ):
            if value.tzinfo is None:
                raise InvariantViolation(f"agent_token.{field_name}.naive")
        if self.expires_at <= self.created_at:
            raise InvariantViolation("agent_token.expiry.not_after_creation")
        if self.last_used_at is not None and self.last_used_at.tzinfo is None:
            raise InvariantViolation("agent_token.last_used_at.naive")
        if self.revoked_at is not None and self.revoked_at.tzinfo is None:
            raise InvariantViolation("agent_token.revoked_at.naive")
        if self.status is AgentTokenStatus.REVOKED and self.revoked_at is None:
            raise InvariantViolation("agent_token.revoked_at.required")
        if self.revoked_at is not None and self.status is not AgentTokenStatus.REVOKED:
            raise InvariantViolation("agent_token.revoked.status")

    def is_active(self, now: datetime) -> bool:
        """True when the token is active and inside its validity window."""
        self._require_aware(now)
        return (
            self.status is AgentTokenStatus.ACTIVE
            and self.created_at <= now < self.expires_at
            and self.revoked_at is None
        )

    def is_expired(self, now: datetime) -> bool:
        """True at or after the expiry instant."""
        self._require_aware(now)
        return now >= self.expires_at

    def revoke(self, *, now: datetime, revoked_by_user_id: UUID) -> None:
        """Revoke the token permanently and record the event."""
        self._require_aware(now)
        if self.status is AgentTokenStatus.REVOKED:
            raise InvalidTransition("agent_token.revoked")
        self.status = AgentTokenStatus.REVOKED
        self.revoked_at = now
        self.revoked_by_user_id = revoked_by_user_id
        self.version += 1
        self.record(
            DomainEvent(
                event_id=new_id(),
                event_type="agent_token.revoked",
                event_version=1,
                occurred_at=now,
                aggregate_type="agent_token",
                aggregate_id=self.id,
                aggregate_version=self.version,
                actor_id=revoked_by_user_id,
                actor_type="user",
                payload={"user_id": str(self.user_id)},
            )
        )

    def mark_used(self, now: datetime) -> None:
        """Record successful use without changing the optimistic-lock version."""
        self._require_aware(now)
        if not self.is_active(now):
            raise InvalidTransition("agent_token.inactive")
        self.last_used_at = now

    @staticmethod
    def _require_aware(value: datetime) -> None:
        if value.tzinfo is None:
            raise InvariantViolation("agent_token.instant.naive")
