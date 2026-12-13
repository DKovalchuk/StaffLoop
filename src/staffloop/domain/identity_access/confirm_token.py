"""Single-use confirmation tokens for the agent two-phase protocol.

The raw value has the documented form ``ct_<32 random bytes base64url>``. Only
``sha256(raw)`` is stored. A token is bound to the agent token (or the offer token for the
public accept flow), the tool, the subject, the canonical arguments hash and the preview
hash; consuming it is a one-way transition.
"""

from __future__ import annotations

import hashlib
import re
import secrets
from dataclasses import dataclass, field
from datetime import datetime
from uuid import UUID, uuid4

from staffloop.domain.shared.errors import InvariantViolation

CONFIRM_TOKEN_PREFIX = "ct_"
_CONFIRM_SECRET = re.compile(r"^[A-Za-z0-9_-]{43}$")
_SHA256_HEX = re.compile(r"^[0-9a-f]{64}$")


@dataclass(frozen=True, slots=True)
class IssuedConfirmToken:
    """The one-time raw value and its stored hash."""

    id: UUID
    raw: str = field(repr=False)
    token_hash: str


def confirm_token_hash(raw: str) -> str:
    """SHA-256 hex digest of the full raw value."""
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def issue_confirm_token(*, token_id: UUID | None = None) -> IssuedConfirmToken:
    """Generate a fresh confirmation token."""
    identifier = token_id or uuid4()
    raw = f"{CONFIRM_TOKEN_PREFIX}{secrets.token_urlsafe(32)}"
    return IssuedConfirmToken(id=identifier, raw=raw, token_hash=confirm_token_hash(raw))


def parse_confirm_token(raw: str) -> str:
    """Validate the format and return the secret part."""
    if not isinstance(raw, str) or not raw.startswith(CONFIRM_TOKEN_PREFIX):
        raise InvariantViolation("confirm_token.format.invalid")
    secret = raw[len(CONFIRM_TOKEN_PREFIX) :]
    if not _CONFIRM_SECRET.match(secret):
        raise InvariantViolation("confirm_token.format.invalid")
    return secret


@dataclass(frozen=True, slots=True)
class ConfirmToken:
    """One persisted confirmation token; consumed is terminal."""

    id: UUID
    organization_id: UUID
    tool: str
    token_hash: str = field(repr=False)
    arguments_hash: str
    preview_hash: str
    expires_at: datetime
    created_at: datetime
    agent_token_id: UUID | None = None
    offer_token_hash: str | None = None
    subject_user_id: UUID | None = None
    facts_hash: str | None = None
    correlation_id: UUID | None = None
    consumed_at: datetime | None = None
    version: int = 0

    def __post_init__(self) -> None:
        if not self.tool:
            raise InvariantViolation("confirm_token.tool.empty")
        for field_name, value in (
            ("token_hash", self.token_hash),
            ("arguments_hash", self.arguments_hash),
            ("preview_hash", self.preview_hash),
        ):
            if not _SHA256_HEX.match(value):
                raise InvariantViolation(f"confirm_token.{field_name}.invalid")
        if self.facts_hash is not None and not _SHA256_HEX.match(self.facts_hash):
            raise InvariantViolation("confirm_token.facts_hash.invalid")
        if self.offer_token_hash is not None and not _SHA256_HEX.match(self.offer_token_hash):
            raise InvariantViolation("confirm_token.offer_token_hash.invalid")
        if self.agent_token_id is None and self.offer_token_hash is None:
            raise InvariantViolation("confirm_token.principal.required")
        for instant_name, instant in (
            ("expires_at", self.expires_at),
            ("created_at", self.created_at),
        ):
            if instant.tzinfo is None:
                raise InvariantViolation(f"confirm_token.{instant_name}.naive")
        if self.expires_at <= self.created_at:
            raise InvariantViolation("confirm_token.expiry.not_after_creation")
        if self.consumed_at is not None and self.consumed_at.tzinfo is None:
            raise InvariantViolation("confirm_token.consumed_at.naive")

    def is_expired(self, now: datetime) -> bool:
        if now.tzinfo is None:
            raise InvariantViolation("confirm_token.instant.naive")
        return now >= self.expires_at

    def is_consumed(self) -> bool:
        return self.consumed_at is not None
