"""Argon2id password adapter.

Parameters follow ``docs/architecture/DATA_MODEL_REVIEW.md`` §3: m=65536 KiB, t=3, p=4.
The salt is generated per password by the library and travels inside the PHC string; only
the PHC string is stored. Rehash-on-login is decided by ``needs_rehash``.
"""

from __future__ import annotations

import secrets

from argon2 import PasswordHasher as _Argon2PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

from staffloop.application.ports.identity import PasswordHasher

MEMORY_COST_KIB = 65536
TIME_COST = 3
PARALLELISM = 4
HASH_LENGTH = 32
SALT_LENGTH = 16


class Argon2idPasswordHasher(PasswordHasher):
    """Verify and rehash local passwords with Argon2id PHC strings."""

    def __init__(
        self,
        *,
        time_cost: int = TIME_COST,
        memory_cost: int = MEMORY_COST_KIB,
        parallelism: int = PARALLELISM,
        hash_len: int = HASH_LENGTH,
        salt_len: int = SALT_LENGTH,
    ) -> None:
        self._hasher = _Argon2PasswordHasher(
            time_cost=time_cost,
            memory_cost=memory_cost,
            parallelism=parallelism,
            hash_len=hash_len,
            salt_len=salt_len,
        )
        self._dummy_hash = self._hasher.hash(secrets.token_urlsafe(24))

    def hash(self, password: str) -> str:
        return self._hasher.hash(password)

    def verify(self, password_hash: str, password: str) -> bool:
        try:
            return self._hasher.verify(password_hash, password)
        except (VerifyMismatchError, VerificationError, InvalidHashError):
            return False

    def needs_rehash(self, password_hash: str) -> bool:
        try:
            return self._hasher.check_needs_rehash(password_hash)
        except InvalidHashError:
            return True

    def verify_unknown(self, password: str) -> None:
        """Spend the same verification cost when the account does not exist."""
        self.verify(self._dummy_hash, password)
