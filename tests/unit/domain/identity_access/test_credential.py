"""LocalCredential invariants and lockout boundaries."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from staffloop.domain.identity_access.credential import LocalCredential
from staffloop.domain.shared.errors import InvariantViolation

pytestmark = pytest.mark.unit

NOW = datetime(2026, 6, 15, 9, 0, tzinfo=UTC)
HASH = "$argon2id$v=19$m=65536,t=3,p=4$c2FsdA$aGFzaA"


def make_credential(**overrides: object) -> LocalCredential:
    values: dict[str, object] = {
        "user_id": uuid4(),
        "password_hash": HASH,
        "password_updated_at": NOW,
    }
    values.update(overrides)
    return LocalCredential(**values)  # type: ignore[arg-type]


def test_accepts_an_argon2id_phc_hash() -> None:
    item = make_credential()
    assert item.password_algo == "argon2id"
    assert not item.is_locked(NOW)


def test_rejects_a_non_argon2id_hash() -> None:
    with pytest.raises(InvariantViolation):
        make_credential(password_hash="plaintext")


def test_rejects_an_unknown_algorithm() -> None:
    with pytest.raises(InvariantViolation):
        make_credential(password_algo="bcrypt", password_hash="$2b$12$hash")


def test_failed_attempts_lock_at_the_boundary() -> None:
    item = make_credential()
    for _ in range(4):
        item.record_failure(NOW, max_attempts=5, lock_for=timedelta(minutes=15))
    assert item.failed_attempts == 4
    assert not item.is_locked(NOW)

    item.record_failure(NOW, max_attempts=5, lock_for=timedelta(minutes=15))
    assert item.failed_attempts == 5
    assert item.is_locked(NOW)
    assert item.locked_until == NOW + timedelta(minutes=15)
    assert not item.is_locked(NOW + timedelta(minutes=15))


def test_successful_login_clears_failures_and_lock() -> None:
    item = make_credential(failed_attempts=5, locked_until=NOW + timedelta(minutes=1))
    item.clear_failures()

    assert item.failed_attempts == 0
    assert item.locked_until is None
    assert not item.is_locked(NOW)


def test_negative_failed_attempts_is_rejected() -> None:
    with pytest.raises(InvariantViolation):
        make_credential(failed_attempts=-1)


def test_repr_hides_the_password_hash() -> None:
    item = make_credential()
    assert HASH not in repr(item)
    assert "password_hash" not in repr(item)


def test_is_locked_rejects_a_naive_instant() -> None:
    with pytest.raises(InvariantViolation):
        make_credential().is_locked(datetime(2026, 6, 15, 9, 0))


def test_updated_at_and_lock_until_must_be_aware() -> None:
    with pytest.raises(InvariantViolation):
        make_credential(password_updated_at=datetime(2026, 6, 15, 9, 0))
    with pytest.raises(InvariantViolation):
        make_credential(locked_until=datetime(2026, 6, 15, 10, 0))


def test_failure_arguments_are_validated() -> None:
    item = make_credential()
    with pytest.raises(InvariantViolation):
        item.record_failure(NOW, max_attempts=0, lock_for=timedelta(minutes=1))
    with pytest.raises(InvariantViolation):
        item.record_failure(NOW, max_attempts=5, lock_for=timedelta(0))
    with pytest.raises(InvariantViolation):
        item.record_failure(
            datetime(2026, 6, 15, 9, 0),
            max_attempts=5,
            lock_for=timedelta(minutes=1),
        )
