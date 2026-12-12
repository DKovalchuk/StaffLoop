"""Server-side session entity: hashes, idle/absolute expiry, revocation."""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from staffloop.domain.identity_access.session import UserSession
from staffloop.domain.shared.errors import InvalidTransition, InvariantViolation

pytestmark = pytest.mark.unit

CREATED = datetime(2026, 6, 15, 9, 0, tzinfo=UTC)
TOKEN_HASH = hashlib.sha256(b"session-token").hexdigest()
CSRF_HASH = hashlib.sha256(b"csrf-token").hexdigest()


def make_session(**overrides: object) -> UserSession:
    values: dict[str, object] = {
        "id": uuid4(),
        "user_id": uuid4(),
        "token_hash": TOKEN_HASH,
        "csrf_hash": CSRF_HASH,
        "created_at": CREATED,
        "idle_expires_at": CREATED + timedelta(minutes=30),
        "absolute_expires_at": CREATED + timedelta(hours=8),
    }
    values.update(overrides)
    return UserSession(**values)  # type: ignore[arg-type]


def test_session_is_active_inside_both_windows() -> None:
    session = make_session()
    assert session.is_active(CREATED + timedelta(minutes=29))


def test_session_rejects_naive_instants() -> None:
    session = make_session()
    with pytest.raises(InvariantViolation):
        session.is_active(datetime(2026, 6, 15, 9, 0))
    with pytest.raises(InvariantViolation):
        session.touch(datetime(2026, 6, 15, 9, 0), idle_ttl=timedelta(minutes=30))


def test_session_expires_at_the_idle_boundary() -> None:
    session = make_session()
    assert not session.is_active(CREATED + timedelta(minutes=30))


def test_session_expires_at_the_absolute_boundary() -> None:
    session = make_session(idle_expires_at=CREATED + timedelta(hours=8))
    assert not session.is_active(CREATED + timedelta(hours=8))


def test_touch_extends_idle_but_never_beyond_absolute() -> None:
    session = make_session()
    session.touch(CREATED + timedelta(minutes=20), idle_ttl=timedelta(minutes=30))
    assert session.idle_expires_at == CREATED + timedelta(minutes=50)
    assert session.last_seen_at == CREATED + timedelta(minutes=20)

    near_absolute = make_session(idle_expires_at=CREATED + timedelta(hours=8))
    near_absolute.touch(CREATED + timedelta(hours=7, minutes=50), idle_ttl=timedelta(minutes=30))
    assert near_absolute.idle_expires_at == near_absolute.absolute_expires_at


def test_touch_rejects_an_expired_or_revoked_session() -> None:
    expired = make_session()
    with pytest.raises(InvalidTransition):
        expired.touch(CREATED + timedelta(hours=1), idle_ttl=timedelta(minutes=30))

    revoked = make_session()
    revoked.revoke(CREATED + timedelta(minutes=1))
    with pytest.raises(InvalidTransition):
        revoked.touch(CREATED + timedelta(minutes=2), idle_ttl=timedelta(minutes=30))


def test_revoke_is_idempotent_and_inactive() -> None:
    session = make_session()
    session.revoke(CREATED + timedelta(minutes=1))
    session.revoke(CREATED + timedelta(minutes=2))

    assert session.revoked_at == CREATED + timedelta(minutes=1)
    assert not session.is_active(CREATED + timedelta(minutes=2))


def test_revoke_before_creation_is_rejected() -> None:
    session = make_session()
    with pytest.raises(InvariantViolation):
        session.revoke(CREATED - timedelta(seconds=1))


def test_repr_hides_token_and_csrf_hashes() -> None:
    session = make_session()
    rendered = repr(session)
    assert TOKEN_HASH not in rendered
    assert CSRF_HASH not in rendered
    assert "token_hash" not in rendered
    assert "csrf_hash" not in rendered


def test_token_and_csrf_hashes_must_be_sha256_hex() -> None:
    with pytest.raises(InvariantViolation):
        make_session(token_hash="not-a-hash")
    with pytest.raises(InvariantViolation):
        make_session(csrf_hash="A" * 64)


def test_expiry_windows_must_be_ordered() -> None:
    with pytest.raises(InvariantViolation):
        make_session(idle_expires_at=CREATED)
    with pytest.raises(InvariantViolation):
        make_session(
            idle_expires_at=CREATED + timedelta(hours=9),
            absolute_expires_at=CREATED + timedelta(hours=8),
        )


def test_timestamps_must_be_aware() -> None:
    with pytest.raises(InvariantViolation):
        make_session(created_at=datetime(2026, 6, 15, 9, 0))
    with pytest.raises(InvariantViolation):
        make_session(idle_expires_at=datetime(2026, 6, 15, 9, 30))
    with pytest.raises(InvariantViolation):
        make_session(revoked_at=datetime(2026, 6, 15, 9, 30))


def test_absolute_expiry_must_follow_creation() -> None:
    with pytest.raises(InvariantViolation):
        make_session(absolute_expires_at=CREATED)


def test_idle_ttl_must_be_positive() -> None:
    session = make_session()
    with pytest.raises(InvariantViolation):
        session.touch(CREATED + timedelta(minutes=1), idle_ttl=timedelta(0))
