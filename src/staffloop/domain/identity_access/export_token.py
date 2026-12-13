"""One-time payroll export download tokens (sha256 at rest, 300-second TTL)."""

from __future__ import annotations

import hashlib
import re
import secrets
from dataclasses import dataclass, field
from datetime import date, datetime
from uuid import UUID, uuid4

from staffloop.domain.documents_notifications.payroll import ExportKind
from staffloop.domain.shared.errors import InvariantViolation

EXPORT_TOKEN_PREFIX = "et_"
_EXPORT_SECRET = re.compile(r"^[A-Za-z0-9_-]{43}$")
_SHA256_HEX = re.compile(r"^[0-9a-f]{64}$")


@dataclass(frozen=True, slots=True)
class IssuedExportToken:
    """The one-time raw value and its stored hash."""

    id: UUID
    raw: str = field(repr=False)
    token_hash: str


def export_token_hash(raw: str) -> str:
    """SHA-256 hex digest of the full raw value."""
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def issue_export_token(*, token_id: UUID | None = None) -> IssuedExportToken:
    """Generate a fresh export download token."""
    identifier = token_id or uuid4()
    raw = f"{EXPORT_TOKEN_PREFIX}{secrets.token_urlsafe(32)}"
    return IssuedExportToken(id=identifier, raw=raw, token_hash=export_token_hash(raw))


def parse_export_token(raw: str) -> str:
    """Validate the format and return the secret part."""
    if not isinstance(raw, str) or not raw.startswith(EXPORT_TOKEN_PREFIX):
        raise InvariantViolation("export_token.format.invalid")
    secret = raw[len(EXPORT_TOKEN_PREFIX) :]
    if not _EXPORT_SECRET.match(secret):
        raise InvariantViolation("export_token.format.invalid")
    return secret


@dataclass(frozen=True, slots=True)
class ExportToken:
    """One persisted export download token; consumed is terminal."""

    id: UUID
    organization_id: UUID
    user_id: UUID
    period_month: date
    export_kind: ExportKind
    token_hash: str = field(repr=False)
    expires_at: datetime
    created_at: datetime
    agent_token_id: UUID | None = None
    consumed_at: datetime | None = None
    version: int = 0

    def __post_init__(self) -> None:
        if not _SHA256_HEX.match(self.token_hash):
            raise InvariantViolation("export_token.token_hash.invalid")
        if not isinstance(self.export_kind, ExportKind):
            raise InvariantViolation("export_token.kind.invalid")
        if (
            isinstance(self.period_month, datetime)
            or not isinstance(self.period_month, date)
            or self.period_month.day != 1
        ):
            raise InvariantViolation("export_token.period.invalid")
        if self.expires_at.tzinfo is None or self.created_at.tzinfo is None:
            raise InvariantViolation("export_token.instant.naive")
        if self.expires_at <= self.created_at:
            raise InvariantViolation("export_token.expiry.not_after_creation")
        if self.consumed_at is not None and self.consumed_at.tzinfo is None:
            raise InvariantViolation("export_token.consumed_at.naive")

    def is_expired(self, now: datetime) -> bool:
        if now.tzinfo is None:
            raise InvariantViolation("export_token.instant.naive")
        return now >= self.expires_at

    def is_consumed(self) -> bool:
        return self.consumed_at is not None
