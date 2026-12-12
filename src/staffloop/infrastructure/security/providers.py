"""Identity-provider adapters.

Tier-0 implements the local password provider. OIDC, SAML, and LDAP providers are declared
in the schema (``auth_providers``) and stay unimplemented until a later task; the port keeps
the login use case independent of the credential technology.
"""

from __future__ import annotations

from staffloop.application.ports.identity import IdentityProvider, PasswordHasher


class LocalPasswordIdentityProvider(IdentityProvider):
    """Argon2id local credentials issued by this application."""

    provider = "local"

    def __init__(self, hasher: PasswordHasher) -> None:
        self._hasher = hasher

    def hash(self, password: str) -> str:
        return self._hasher.hash(password)

    def verify(self, password_hash: str, password: str) -> bool:
        return self._hasher.verify(password_hash, password)

    def needs_rehash(self, password_hash: str) -> bool:
        return self._hasher.needs_rehash(password_hash)

    def verify_unknown(self, password: str) -> None:
        self._hasher.verify_unknown(password)
