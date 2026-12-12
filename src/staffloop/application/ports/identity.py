"""Ports for authentication and the identity profile the session exposes.

T03a covers the credential/session surface and the profile read model. RBAC policy,
delegation, and administration ports are added by the next slices.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol
from uuid import UUID

from staffloop.application.ports.platform import AuditLog, EventLog
from staffloop.domain.identity_access.session import UserSession
from staffloop.domain.identity_access.user import User
from staffloop.domain.shared.errors import DomainError


class ApplicationError(DomainError):
    """A use-case level failure with the HTTP status the boundary must return."""

    def __init__(self, code: str, *, status: int = 409) -> None:
        self.status = status
        super().__init__(code)


class AuthenticationFailed(DomainError):
    """Credentials or a session did not authenticate the principal."""

    def __init__(self, code: str, *, status: int = 401) -> None:
        self.status = status
        super().__init__(code)


class RateLimited(DomainError):
    """Too many login attempts; the caller must retry after the advertised delay."""

    def __init__(self, retry_after: int) -> None:
        self.retry_after = retry_after
        super().__init__("rate_limited")


class PasswordHasher(Protocol):
    """Argon2id password hashing and verification."""

    def hash(self, password: str) -> str: ...

    def verify(self, password_hash: str, password: str) -> bool: ...

    def needs_rehash(self, password_hash: str) -> bool: ...

    def verify_unknown(self, password: str) -> None:
        """Run a verification against a dummy hash to keep timing comparable."""


class IdentityProvider(Protocol):
    """Verify one credential for a named provider."""

    provider: str

    def hash(self, password: str) -> str: ...

    def verify(self, password_hash: str, password: str) -> bool: ...

    def needs_rehash(self, password_hash: str) -> bool: ...

    def verify_unknown(self, password: str) -> None:
        """Run a dummy verification so an unknown account is not a timing oracle."""


@dataclass(frozen=True, slots=True)
class IssuedSessionTokens:
    """Raw values produced once; only their hashes are persisted."""

    token: str
    token_hash: str
    csrf_token: str
    csrf_hash: str
    cookie_value: str


class SessionTokenCodec(Protocol):
    """Create and read signed session cookies; derive the CSRF token."""

    def issue(self) -> IssuedSessionTokens: ...

    def read_cookie(self, cookie_value: str | None) -> str | None:
        """Return the raw token when the signature is valid, else None."""

    def token_hash(self, token: str) -> str: ...

    def csrf_for(self, token: str) -> str: ...


@dataclass(frozen=True, slots=True)
class AccessProfile:
    """Resolved principal identity: account, employee link, roles, and locale."""

    user_id: UUID
    organization_id: UUID
    person_id: UUID
    user_version: int
    email: str
    display_name: str
    employee_id: UUID | None
    org_unit_ids: tuple[UUID, ...]
    role_codes: tuple[str, ...]
    primary_role_code: str | None
    preferred_locale: str
    is_active: bool


class UserRepository(Protocol):
    def get(self, user_id: UUID) -> User | None: ...

    def find_by_local_email(self, email: str) -> User | None: ...

    def add(self, user: User) -> None: ...

    def save(self, user: User, *, expected_version: int) -> None: ...


class SessionRepository(Protocol):
    def get_by_token_hash(self, token_hash: str) -> UserSession | None: ...

    def add(self, session: UserSession) -> None: ...

    def save(self, session: UserSession) -> None: ...

    def revoke(self, session: UserSession) -> None: ...

    def revoke_all_for_user(self, user_id: UUID, now: datetime) -> int: ...


class AccessDirectory(Protocol):
    """Read model for the principal profile returned by the session."""

    def default_organization_id(self) -> UUID: ...

    def load_profile(self, user_id: UUID, *, now: datetime) -> AccessProfile | None: ...


class UnitOfWork(Protocol):
    users: UserRepository
    sessions: SessionRepository
    directory: AccessDirectory
    audit: AuditLog
    events: EventLog

    def __enter__(self) -> UnitOfWork: ...

    def __exit__(self, exc_type: object, exc: object, traceback: object) -> bool | None: ...

    def commit(self) -> None: ...

    def rollback(self) -> None: ...


UnitOfWorkFactory = Callable[[], UnitOfWork]
