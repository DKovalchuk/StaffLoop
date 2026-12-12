"""Server-side session entity.

The database stores only SHA-256 hashes of the cookie token and CSRF token. Sessions have an
idle window and an absolute window; touching a session can extend the idle expiry but never
the absolute expiry.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from uuid import UUID

from staffloop.domain.shared.entity import Entity
from staffloop.domain.shared.errors import InvalidTransition, InvariantViolation

_SHA256_HEX = re.compile(r"^[0-9a-f]{64}$")


@dataclass(eq=False, kw_only=True)
class UserSession(Entity[UUID]):
    """Authenticated browser session, persisted separately from the user aggregate."""

    user_id: UUID
    token_hash: str = field(repr=False)
    csrf_hash: str = field(repr=False)
    created_at: datetime
    idle_expires_at: datetime
    absolute_expires_at: datetime
    last_seen_at: datetime | None = None
    revoked_at: datetime | None = None
    ip_address: str | None = field(default=None, repr=False)
    user_agent: str | None = field(default=None, repr=False)

    def __post_init__(self) -> None:
        if not _SHA256_HEX.match(self.token_hash):
            raise InvariantViolation("session.token_hash.invalid")
        if not _SHA256_HEX.match(self.csrf_hash):
            raise InvariantViolation("session.csrf_hash.invalid")
        if self.created_at.tzinfo is None:
            raise InvariantViolation("session.created_at.naive")
        if self.idle_expires_at.tzinfo is None or self.absolute_expires_at.tzinfo is None:
            raise InvariantViolation("session.expiry.naive")
        if self.idle_expires_at <= self.created_at:
            raise InvariantViolation("session.idle_expiry.not_after_creation")
        if self.absolute_expires_at <= self.created_at:
            raise InvariantViolation("session.absolute_expiry.not_after_creation")
        if self.idle_expires_at > self.absolute_expires_at:
            raise InvariantViolation("session.idle_expiry.after_absolute")
        if self.revoked_at is not None and self.revoked_at.tzinfo is None:
            raise InvariantViolation("session.revoked_at.naive")

    def is_active(self, now: datetime) -> bool:
        """True before the idle and absolute boundaries and when not revoked."""
        self._require_aware(now)
        return (
            self.revoked_at is None
            and self.created_at <= now < self.idle_expires_at
            and now < self.absolute_expires_at
        )

    def touch(self, now: datetime, *, idle_ttl: timedelta) -> None:
        """Record activity and extend idle expiry up to the absolute boundary."""
        self._require_aware(now)
        if idle_ttl <= timedelta(0):
            raise InvariantViolation("session.idle_ttl.invalid")
        if not self.is_active(now):
            raise InvalidTransition("session.touch", details={"session_id": str(self.id)})
        self.last_seen_at = now
        self.idle_expires_at = min(now + idle_ttl, self.absolute_expires_at)

    def revoke(self, now: datetime) -> None:
        """Revoke the session; repeated revocations keep the first instant."""
        self._require_aware(now)
        if now < self.created_at:
            raise InvariantViolation("session.revoke.before_creation")
        if self.revoked_at is None:
            self.revoked_at = now

    def _require_aware(self, now: datetime) -> None:
        if now.tzinfo is None:
            raise InvariantViolation("session.instant.naive")
