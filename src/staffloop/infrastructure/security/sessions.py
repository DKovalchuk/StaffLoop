"""Signed session cookies and derived CSRF tokens.

The cookie carries a random 256-bit token plus an HMAC signature. The database stores only
the SHA-256 hash of the token. The CSRF token is derived from the raw token with a
server-side HMAC, so ``GET /me`` can return it without persisting the plaintext, while the
session row keeps only its hash for comparison.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets

from itsdangerous import BadSignature, Signer

from staffloop.application.ports.identity import (
    IssuedSessionTokens,
    SessionTokenCodec,
)

_TOKEN_BYTES = 32
_CSRF_PREFIX = b"sl_csrf:"


class SignedSessionTokenCodec(SessionTokenCodec):
    """Issue and read signed session cookies."""

    def __init__(self, secret_key: str, *, cookie_salt: str = "sl_session") -> None:
        if not secret_key:
            raise ValueError("session codec requires a secret key")
        self._signer = Signer(secret_key, salt=cookie_salt, digest_method=hashlib.sha256)
        self._csrf_key = secret_key.encode("utf-8")

    def issue(self) -> IssuedSessionTokens:
        token = secrets.token_urlsafe(_TOKEN_BYTES)
        csrf_token = self.csrf_for(token)
        return IssuedSessionTokens(
            token=token,
            token_hash=self.token_hash(token),
            csrf_token=csrf_token,
            csrf_hash=self.token_hash(csrf_token),
            cookie_value=self._signer.sign(token).decode("ascii"),
        )

    def read_cookie(self, cookie_value: str | None) -> str | None:
        if not cookie_value:
            return None
        try:
            unsigned = self._signer.unsign(cookie_value)
        except BadSignature:
            return None
        return unsigned.decode("utf-8")

    def token_hash(self, token: str) -> str:
        return hashlib.sha256(token.encode("utf-8")).hexdigest()

    def csrf_for(self, token: str) -> str:
        digest = hmac.new(self._csrf_key, _CSRF_PREFIX + token.encode("utf-8"), hashlib.sha256)
        return base64.urlsafe_b64encode(digest.digest()).rstrip(b"=").decode("ascii")
