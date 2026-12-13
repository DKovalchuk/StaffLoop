"""SQLAlchemy repositories for users and server-side sessions."""

from __future__ import annotations

from datetime import datetime
from typing import Any, cast
from uuid import UUID

from sqlalchemy import func, insert, select, update
from sqlalchemy.engine import CursorResult
from sqlalchemy.orm import Session

from staffloop.domain.identity_access.session import UserSession
from staffloop.domain.identity_access.user import User
from staffloop.domain.shared.errors import (
    ConcurrencyConflict,
    InvalidTransition,
    InvariantViolation,
)
from staffloop.infrastructure.db.mappers.user import (
    credential_to_row,
    identity_to_row,
    session_to_domain,
    session_to_row,
    user_to_domain,
    user_to_row,
)
from staffloop.infrastructure.db.tables.identity_access import (
    auth_identities,
    local_credentials,
    user_sessions,
    users,
)


class SqlUserRepository:
    """Load and save the User aggregate with identities and the local credential."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def get(self, user_id: UUID) -> User | None:
        row = self._session.execute(select(users).where(users.c.id == user_id)).one_or_none()
        if row is None:
            return None
        identities = self._session.execute(
            select(auth_identities)
            .where(auth_identities.c.user_id == user_id)
            .order_by(auth_identities.c.created_at, auth_identities.c.provider)
        ).all()
        credential = self._session.execute(
            select(local_credentials).where(local_credentials.c.user_id == user_id)
        ).one_or_none()
        return user_to_domain(row, list(identities), credential)

    def find_by_local_email(self, email: str) -> User | None:
        user_id = self._session.execute(
            select(auth_identities.c.user_id)
            .where(
                auth_identities.c.provider == "local",
                func.lower(auth_identities.c.email_at_provider) == email.strip().lower(),
            )
            .order_by(auth_identities.c.created_at)
            .limit(1)
        ).scalar_one_or_none()
        return self.get(user_id) if user_id is not None else None

    def find_by_person(self, person_id: UUID) -> User | None:
        user_id = self._session.execute(
            select(users.c.id).where(users.c.person_id == person_id).order_by(users.c.created_at)
        ).scalar_one_or_none()
        return self.get(user_id) if user_id is not None else None

    def add(self, user: User) -> None:
        self._session.execute(insert(users).values(**user_to_row(user)))
        for identity in user.identities:
            self._session.execute(insert(auth_identities).values(**identity_to_row(identity)))
        if user.credential is not None:
            self._session.execute(
                insert(local_credentials).values(**credential_to_row(user.credential))
            )
        self._session.flush()

    def save(self, user: User, *, expected_version: int) -> None:
        if user.version <= expected_version:
            raise ConcurrencyConflict(
                "user.version.not_advanced",
                details={
                    "user_id": str(user.id),
                    "expected": expected_version,
                    "actual": user.version,
                },
            )
        result = cast(
            "CursorResult[Any]",
            self._session.execute(
                update(users)
                .where(users.c.id == user.id, users.c.version == expected_version)
                .values(**user_to_row(user), updated_at=func.now())
            ),
        )
        if result.rowcount == 0:
            raise ConcurrencyConflict(
                "user.version.stale",
                details={"user_id": str(user.id), "expected": expected_version},
            )
        identities = [identity_to_row(identity) for identity in user.identities]
        existing_ids: set[UUID] = set(
            self._session.execute(
                select(auth_identities.c.id).where(
                    auth_identities.c.id.in_([identity["id"] for identity in identities])
                )
            ).scalars()
        )
        for identity in identities:
            self._upsert_identity(identity, exists=identity["id"] in existing_ids)
        if user.credential is not None:
            self._upsert_credential(credential_to_row(user.credential))
        self._session.flush()

    def _upsert_identity(self, values: dict[str, Any], *, exists: bool) -> None:
        if not exists:
            self._session.execute(insert(auth_identities).values(**values))
        else:
            self._session.execute(
                update(auth_identities).where(auth_identities.c.id == values["id"]).values(**values)
            )

    def _upsert_credential(self, values: dict[str, Any]) -> None:
        exists = self._session.execute(
            select(local_credentials.c.user_id).where(
                local_credentials.c.user_id == values["user_id"]
            )
        ).scalar_one_or_none()
        if exists is None:
            self._session.execute(insert(local_credentials).values(**values))
        else:
            self._session.execute(
                update(local_credentials)
                .where(local_credentials.c.user_id == values["user_id"])
                .values(**values, updated_at=func.now())
            )


class SqlUserSessionRepository:
    """Load, persist, and bulk-revoke server-side sessions."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def get_by_token_hash(self, token_hash: str) -> UserSession | None:
        row = self._session.execute(
            select(user_sessions).where(user_sessions.c.token_hash == token_hash)
        ).one_or_none()
        return session_to_domain(row) if row is not None else None

    def add(self, session: UserSession) -> None:
        self._session.execute(insert(user_sessions).values(**session_to_row(session)))
        self._session.flush()

    def save(self, session: UserSession) -> None:
        """Touch an active session; revocation is a separate, one-way operation."""
        if session.revoked_at is not None:
            raise InvalidTransition(
                "session.save.revoked",
                details={"session_id": str(session.id)},
            )
        result = cast(
            "CursorResult[Any]",
            self._session.execute(
                update(user_sessions)
                .where(user_sessions.c.id == session.id, user_sessions.c.revoked_at.is_(None))
                .values(
                    last_seen_at=session.last_seen_at or session.created_at,
                    idle_expires_at=session.idle_expires_at,
                )
            ),
        )
        if result.rowcount == 0:
            raise ConcurrencyConflict(
                "session.revoked_or_missing",
                details={"session_id": str(session.id)},
            )
        self._session.flush()

    def revoke(self, session: UserSession) -> None:
        """Set ``revoked_at`` once; a second revoke is a no-op."""
        if session.revoked_at is None:
            raise InvariantViolation("session.revoke.revoked_at_required")
        self._session.execute(
            update(user_sessions)
            .where(user_sessions.c.id == session.id, user_sessions.c.revoked_at.is_(None))
            .values(revoked_at=session.revoked_at)
        )
        self._session.flush()

    def revoke_all_for_user(self, user_id: UUID, now: datetime) -> int:
        result = cast(
            "CursorResult[Any]",
            self._session.execute(
                update(user_sessions)
                .where(user_sessions.c.user_id == user_id, user_sessions.c.revoked_at.is_(None))
                .values(revoked_at=now)
            ),
        )
        return int(result.rowcount or 0)
