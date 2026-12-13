"""User account aggregate.

A login account is separate from the natural person (``people``) and from the contact data.
Authentication identities and the optional local credential belong to the aggregate; server
sessions are persisted separately and never loaded with a user.

The aggregate never hashes passwords, creates raw tokens, or reads the wall clock. Callers
supply verified hashes, instants, and identities.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import StrEnum
from uuid import UUID

from staffloop.domain.identity_access.credential import LocalCredential
from staffloop.domain.shared.entity import AggregateRoot, Entity
from staffloop.domain.shared.errors import InvalidTransition, InvariantViolation
from staffloop.domain.shared.events import DomainEvent
from staffloop.domain.shared.ids import new_id

_LOCALE = re.compile(r"^[a-z]{2}(-[A-Z]{2})?$")
_PROVIDER = re.compile(r"^[a-z][a-z0-9_]*$")
_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class UserStatus(StrEnum):
    INVITED = "invited"
    ACTIVE = "active"
    SUSPENDED = "suspended"
    DISABLED = "disabled"


@dataclass(eq=False, kw_only=True)
class AuthIdentity(Entity[UUID]):
    """Stable external identity key; email is an attribute, never the key."""

    organization_id: UUID
    user_id: UUID
    provider: str
    issuer: str
    subject: str = field(repr=False)
    email_at_provider: str | None = field(default=None, repr=False)
    email_verified: bool = False
    created_at: datetime
    last_used_at: datetime | None = None

    def __post_init__(self) -> None:
        if not _PROVIDER.match(self.provider):
            raise InvariantViolation(
                "identity.provider.invalid", details={"provider": self.provider}
            )
        if not self.issuer.strip():
            raise InvariantViolation("identity.issuer.empty")
        if not self.subject.strip():
            raise InvariantViolation("identity.subject.empty")
        if self.email_at_provider is not None and not _EMAIL.match(self.email_at_provider):
            raise InvariantViolation("identity.email.invalid")
        if self.created_at.tzinfo is None:
            raise InvariantViolation("identity.created_at.naive")


@dataclass(eq=False, kw_only=True)
class User(AggregateRoot[UUID]):
    """Login account; roles are assigned through ``user_role_assignments``."""

    organization_id: UUID
    person_id: UUID
    status: UserStatus
    preferred_locale: str | None = None
    is_demo: bool = False
    last_login_at: datetime | None = None
    deactivated_at: datetime | None = None
    deactivation_reason: str | None = None
    identities: tuple[AuthIdentity, ...] = field(default_factory=tuple, repr=False)
    credential: LocalCredential | None = field(default=None, repr=False)

    def __post_init__(self) -> None:
        if self.preferred_locale is not None and not _LOCALE.match(self.preferred_locale):
            raise InvariantViolation(
                "user.locale.invalid", details={"locale": self.preferred_locale}
            )
        if self.deactivated_at is not None and self.deactivated_at.tzinfo is None:
            raise InvariantViolation("user.deactivated_at.naive")

        providers: set[str] = set()
        for identity in self.identities:
            if identity.user_id != self.id:
                raise InvariantViolation("user.identity.belongs_to_another_user")
            if identity.organization_id != self.organization_id:
                raise InvariantViolation("user.identity.organization_mismatch")
            if identity.provider in providers:
                raise InvariantViolation(
                    "user.identity.provider_duplicate",
                    details={"provider": identity.provider},
                )
            providers.add(identity.provider)

        if self.status is UserStatus.ACTIVE and not self.identities:
            raise InvariantViolation("user.active.identity_required")
        if (
            self.status in {UserStatus.DISABLED, UserStatus.SUSPENDED}
            and self.deactivated_at is None
        ):
            raise InvariantViolation("user.deactivated_at.required")
        if self.status is UserStatus.ACTIVE and self.deactivated_at is not None:
            raise InvariantViolation("user.active.deactivated")

        if self.credential is not None:
            if self.credential.user_id != self.id:
                raise InvariantViolation("user.credential.belongs_to_another_user")
            if "local" not in providers:
                raise InvariantViolation("user.credential.local_identity_required")

    @property
    def is_active(self) -> bool:
        return self.status is UserStatus.ACTIVE

    @classmethod
    def register(
        cls,
        *,
        user_id: UUID,
        organization_id: UUID,
        person_id: UUID,
        identity: AuthIdentity,
        now: datetime,
        preferred_locale: str | None = "ru",
        is_demo: bool = False,
    ) -> User:
        """Create an active account with its first identity."""
        user = cls(
            id=user_id,
            organization_id=organization_id,
            person_id=person_id,
            status=UserStatus.ACTIVE,
            preferred_locale=preferred_locale,
            is_demo=is_demo,
            identities=(identity,),
        )
        user._record_event("user.created", now)
        return user

    @classmethod
    def invite(
        cls,
        *,
        user_id: UUID,
        organization_id: UUID,
        person_id: UUID,
        now: datetime,
        preferred_locale: str | None = "ru",
        is_demo: bool = False,
    ) -> User:
        """Create an invited account with no identity yet."""
        user = cls(
            id=user_id,
            organization_id=organization_id,
            person_id=person_id,
            status=UserStatus.INVITED,
            preferred_locale=preferred_locale,
            is_demo=is_demo,
        )
        user._record_event("user.created", now)
        return user

    def activate(self, *, identity: AuthIdentity, now: datetime) -> None:
        """Accept an invitation by linking its first identity."""
        self._require(UserStatus.INVITED, "user.activate")
        self._require_aware(now)
        if identity.user_id != self.id:
            raise InvariantViolation("user.identity.belongs_to_another_user")
        if identity.organization_id != self.organization_id:
            raise InvariantViolation("user.identity.organization_mismatch")
        if identity.provider in {item.provider for item in self.identities}:
            raise InvariantViolation("user.identity.provider_duplicate")
        self.identities = (*self.identities, identity)
        self.status = UserStatus.ACTIVE
        self._touch()

    def link_identity(self, identity: AuthIdentity) -> None:
        """Attach an additional provider identity."""
        if self.status is UserStatus.DISABLED:
            raise InvalidTransition("user.identity.link_disabled")
        if identity.user_id != self.id:
            raise InvariantViolation("user.identity.belongs_to_another_user")
        if identity.organization_id != self.organization_id:
            raise InvariantViolation("user.identity.organization_mismatch")
        if identity.provider in {item.provider for item in self.identities}:
            raise InvariantViolation(
                "user.identity.provider_duplicate",
                details={"provider": identity.provider},
            )
        self.identities = (*self.identities, identity)
        self._touch()

    def set_credential(self, credential: LocalCredential) -> None:
        """Attach a local password credential to a local identity."""
        if not any(item.provider == "local" for item in self.identities):
            raise InvariantViolation("user.credential.local_identity_required")
        if credential.user_id != self.id:
            raise InvariantViolation("user.credential.belongs_to_another_user")
        self.credential = credential
        self._touch()

    def change_preferred_locale(self, locale: str, now: datetime) -> None:
        """Persist the user's UI language choice; only supported locales are accepted."""
        self._require_aware(now)
        if locale not in {"ru", "ro", "en"}:
            raise InvariantViolation("user.locale.invalid", details={"locale": locale})
        if self.preferred_locale == locale:
            return
        self.preferred_locale = locale
        self._record_event("user.locale_changed", now, locale=locale)

    def record_login(self, now: datetime) -> None:
        """Record a successful authentication; only active accounts can log in."""
        self._require(UserStatus.ACTIVE, "user.login")
        self._require_aware(now)
        self.last_login_at = now
        self._touch()

    def record_credential_failure(
        self,
        now: datetime,
        *,
        max_attempts: int,
        lock_for: timedelta,
    ) -> None:
        """Count a failed password verification through the aggregate version."""
        if self.credential is None:
            raise InvariantViolation("user.credential.missing")
        self.credential.record_failure(now, max_attempts=max_attempts, lock_for=lock_for)
        self._touch()

    def clear_credential_failures(self) -> None:
        """Reset the lockout counter after a successful password verification."""
        if self.credential is None:
            raise InvariantViolation("user.credential.missing")
        self.credential.clear_failures()
        self._touch()

    def disable(self, *, reason: str | None, now: datetime) -> None:
        """Disable access. Idempotent only for an already disabled account is rejected."""
        if self.status is UserStatus.DISABLED:
            raise InvalidTransition("user.disable", details={"status": self.status.value})
        self._require_aware(now)
        self.status = UserStatus.DISABLED
        self.deactivated_at = now
        self.deactivation_reason = reason
        self._record_event("user.disabled", now, reason=reason)

    def enable(self, *, now: datetime) -> None:
        """Re-enable a disabled account that still has an identity."""
        self._require(UserStatus.DISABLED, "user.enable")
        self._require_aware(now)
        if not self.identities:
            raise InvariantViolation("user.active.identity_required")
        self.status = UserStatus.ACTIVE
        self.deactivated_at = None
        self.deactivation_reason = None
        self._record_event("user.enabled", now)

    def _require(self, allowed: UserStatus | set[UserStatus], code: str) -> None:
        allowed_set = allowed if isinstance(allowed, set) else {allowed}
        if self.status not in allowed_set:
            raise InvalidTransition(code, details={"status": self.status.value})

    def _touch(self) -> None:
        self.version += 1

    def _require_aware(self, now: datetime) -> None:
        if now.tzinfo is None:
            raise InvariantViolation("user.instant.naive")

    def _record_event(self, event_type: str, now: datetime, **payload: object) -> None:
        self._require_aware(now)
        self._touch()
        self.record(
            DomainEvent(
                event_id=new_id(),
                event_type=event_type,
                event_version=1,
                occurred_at=now,
                aggregate_type="user",
                aggregate_id=self.id,
                aggregate_version=self.version,
                actor_type="system",
                payload=dict(payload),
            )
        )

    @classmethod
    def reconstitute(cls, **values: object) -> User:
        """Rebuild from persistence without emitting events."""
        return cls(**values)  # type: ignore[arg-type]
