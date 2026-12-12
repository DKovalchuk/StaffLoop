"""Local password credential value.

Only the Argon2id PHC string is stored: the algorithm, parameters, salt, and hash travel in
one value. Hashing and verification live in the authentication adapter (T03); the domain
validates shape, lockout counters, and the embedded algorithm marker.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from uuid import UUID

from staffloop.domain.shared.errors import InvariantViolation

_ARGON2ID_PHC = re.compile(
    r"^\$argon2id\$v=\d+\$m=\d+,t=\d+,p=\d+\$[A-Za-z0-9+/]+\$[A-Za-z0-9+/]+=*$"
)


@dataclass(eq=True, kw_only=True)
class LocalCredential:
    """Password material for one local identity."""

    user_id: UUID
    password_hash: str = field(repr=False)
    password_updated_at: datetime
    password_algo: str = "argon2id"
    must_change: bool = False
    failed_attempts: int = 0
    locked_until: datetime | None = None

    def __post_init__(self) -> None:
        if self.password_algo != "argon2id":
            raise InvariantViolation(
                "credential.algo.unsupported",
                details={"algo": self.password_algo},
            )
        if not _ARGON2ID_PHC.match(self.password_hash):
            raise InvariantViolation("credential.hash.not_argon2id_phc")
        if self.password_updated_at.tzinfo is None:
            raise InvariantViolation("credential.updated_at.naive")
        if self.failed_attempts < 0:
            raise InvariantViolation("credential.failed_attempts.negative")
        if self.locked_until is not None and self.locked_until.tzinfo is None:
            raise InvariantViolation("credential.locked_until.naive")

    def is_locked(self, now: datetime) -> bool:
        """True while the lockout window is open; the boundary instant is unlocked."""
        self._require_aware(now)
        return self.locked_until is not None and now < self.locked_until

    def record_failure(
        self,
        now: datetime,
        *,
        max_attempts: int,
        lock_for: timedelta,
    ) -> None:
        """Count a failed verification and open the lockout at the threshold."""
        self._require_aware(now)
        if max_attempts < 1:
            raise InvariantViolation("credential.max_attempts.invalid")
        if lock_for <= timedelta(0):
            raise InvariantViolation("credential.lock_for.invalid")
        self.failed_attempts += 1
        if self.failed_attempts >= max_attempts:
            self.locked_until = now + lock_for

    def clear_failures(self) -> None:
        """Reset the counter after a successful verification."""
        self.failed_attempts = 0
        self.locked_until = None

    def _require_aware(self, now: datetime) -> None:
        if now.tzinfo is None:
            raise InvariantViolation("credential.instant.naive")
