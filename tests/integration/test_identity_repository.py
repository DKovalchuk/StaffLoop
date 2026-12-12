"""User, credential, identity and session persistence round-trips."""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from staffloop.domain.identity_access.credential import LocalCredential
from staffloop.domain.identity_access.session import UserSession
from staffloop.domain.identity_access.user import AuthIdentity, User, UserStatus
from staffloop.domain.shared.errors import (
    ConcurrencyConflict,
    InvalidTransition,
    InvariantViolation,
)
from staffloop.infrastructure.db.repositories.user import (
    SqlUserRepository,
    SqlUserSessionRepository,
)
from tests.integration.support import MigratedDb

pytestmark = pytest.mark.integration

NOW = datetime(2026, 6, 15, 9, 0, tzinfo=UTC)
ORG = UUID("11000000-0000-4000-8000-000000000001")
PERSON = UUID("11000000-0000-4000-8000-000000000002")
HASH = "$argon2id$v=19$m=65536,t=3,p=4$c2FsdA$aGFzaA"


def seed_org_person(engine: object) -> None:
    with engine.begin() as connection:  # type: ignore[attr-defined]
        connection.execute(
            text(
                "INSERT INTO organizations (id, code, name, legal_name, country_code) "
                "VALUES (:id, 'ORG-USR', 'StaffLoop', 'StaffLoop SRL', 'MD')"
            ),
            {"id": ORG},
        )
        connection.execute(
            text(
                "INSERT INTO people (id, organization_id, first_name, last_name, locale) "
                "VALUES (:id, :org, 'Test', 'User', 'ru')"
            ),
            {"id": PERSON, "org": ORG},
        )


def make_user() -> User:
    user_id = uuid4()
    identity = AuthIdentity(
        id=uuid4(),
        organization_id=ORG,
        user_id=user_id,
        provider="local",
        issuer="staffloop",
        subject="test.user@example.invalid",
        email_at_provider="test.user@example.invalid",
        email_verified=True,
        created_at=NOW,
    )
    return User.register(
        user_id=user_id,
        organization_id=ORG,
        person_id=PERSON,
        identity=identity,
        now=NOW,
        preferred_locale="ru",
        is_demo=False,
    )


def make_session(user_id: UUID) -> UserSession:
    return UserSession(
        id=uuid4(),
        user_id=user_id,
        token_hash=hashlib.sha256(b"token").hexdigest(),
        csrf_hash=hashlib.sha256(b"csrf").hexdigest(),
        created_at=NOW,
        idle_expires_at=NOW + timedelta(minutes=30),
        absolute_expires_at=NOW + timedelta(hours=8),
    )


def test_user_round_trip_disable_and_optimistic_lock(migrated_db: MigratedDb) -> None:
    seed_org_person(migrated_db.engine)
    user = make_user()
    user.set_credential(
        LocalCredential(
            user_id=user.id,
            password_hash=HASH,
            password_updated_at=NOW,
        )
    )

    with Session(migrated_db.engine) as session, session.begin():
        SqlUserRepository(session).add(user)

    with Session(migrated_db.engine) as session:
        loaded = SqlUserRepository(session).get(user.id)

    assert loaded is not None
    assert loaded.status is UserStatus.ACTIVE
    assert loaded.version == 2
    assert loaded.identities[0].provider == "local"
    assert loaded.credential is not None
    assert loaded.credential.password_hash == HASH

    loaded.link_identity(
        AuthIdentity(
            id=uuid4(),
            organization_id=ORG,
            user_id=user.id,
            provider="oidc",
            issuer="corporate",
            subject="test.user",
            created_at=NOW,
        )
    )
    assert loaded.credential is not None
    loaded.credential.record_failure(NOW, max_attempts=5, lock_for=timedelta(minutes=15))
    with Session(migrated_db.engine) as session, session.begin():
        SqlUserRepository(session).save(loaded, expected_version=2)

    loaded.disable(reason="maternity_leave_delegation", now=NOW)
    with Session(migrated_db.engine) as session, session.begin():
        SqlUserRepository(session).save(loaded, expected_version=3)

    with Session(migrated_db.engine) as session:
        reloaded = SqlUserRepository(session).get(user.id)
        assert reloaded is not None
        assert reloaded.status is UserStatus.DISABLED
        assert reloaded.deactivated_at == NOW
        assert {item.provider for item in reloaded.identities} == {"local", "oidc"}
        assert reloaded.credential is not None
        assert reloaded.credential.failed_attempts == 1
        with pytest.raises(ConcurrencyConflict):
            SqlUserRepository(session).save(reloaded, expected_version=3)


def test_session_round_trip_touch_revoke_and_revoke_all(migrated_db: MigratedDb) -> None:
    seed_org_person(migrated_db.engine)
    user = make_user()
    with Session(migrated_db.engine) as session, session.begin():
        SqlUserRepository(session).add(user)

    first = make_session(user.id)
    second = UserSession(
        id=uuid4(),
        user_id=user.id,
        token_hash=hashlib.sha256(b"second-token").hexdigest(),
        csrf_hash=hashlib.sha256(b"second-csrf").hexdigest(),
        created_at=NOW,
        idle_expires_at=NOW + timedelta(minutes=30),
        absolute_expires_at=NOW + timedelta(hours=8),
    )
    with Session(migrated_db.engine) as session, session.begin():
        repository = SqlUserSessionRepository(session)
        repository.add(first)
        repository.add(second)

    with Session(migrated_db.engine) as session:
        loaded = SqlUserSessionRepository(session).get_by_token_hash(first.token_hash)
    assert loaded is not None
    loaded.touch(NOW + timedelta(minutes=10), idle_ttl=timedelta(minutes=30))
    with Session(migrated_db.engine) as session, session.begin():
        SqlUserSessionRepository(session).save(loaded)

    with Session(migrated_db.engine) as session:
        touched = SqlUserSessionRepository(session).get_by_token_hash(first.token_hash)
        assert touched is not None
        assert touched.idle_expires_at == NOW + timedelta(minutes=40)

    with Session(migrated_db.engine) as session, session.begin():
        stale = loaded
        assert SqlUserSessionRepository(session).revoke_all_for_user(user.id, NOW) == 2

    with Session(migrated_db.engine) as session:
        repository = SqlUserSessionRepository(session)
        with pytest.raises(ConcurrencyConflict):
            repository.save(stale)
        assert repository.get_by_token_hash(first.token_hash) is not None
        assert repository.get_by_token_hash("0" * 64) is None
        row = session.execute(
            text("SELECT count(*) FROM user_sessions WHERE revoked_at = :now"),
            {"now": NOW},
        ).scalar_one()
        assert row == 2


def test_credential_first_save_and_stale_credential_write(migrated_db: MigratedDb) -> None:
    seed_org_person(migrated_db.engine)
    user = make_user()
    with Session(migrated_db.engine) as session, session.begin():
        SqlUserRepository(session).add(user)

    with Session(migrated_db.engine) as session:
        loaded = SqlUserRepository(session).get(user.id)
    assert loaded is not None
    loaded.set_credential(
        LocalCredential(user_id=loaded.id, password_hash=HASH, password_updated_at=NOW)
    )
    with Session(migrated_db.engine) as session, session.begin():
        SqlUserRepository(session).save(loaded, expected_version=1)

    with Session(migrated_db.engine) as session:
        with_credential = SqlUserRepository(session).get(user.id)
    assert with_credential is not None
    assert with_credential.credential is not None

    with_credential.credential.record_failure(NOW, max_attempts=5, lock_for=timedelta(minutes=15))
    with (
        pytest.raises(ConcurrencyConflict),
        Session(migrated_db.engine) as write_session,
        write_session.begin(),
    ):
        SqlUserRepository(write_session).save(with_credential, expected_version=2)

    with Session(migrated_db.engine) as session:
        unchanged = SqlUserRepository(session).get(user.id)
    assert unchanged is not None
    assert unchanged.credential is not None
    assert unchanged.credential.failed_attempts == 0

    unchanged.record_credential_failure(NOW, max_attempts=5, lock_for=timedelta(minutes=15))
    with Session(migrated_db.engine) as session, session.begin():
        SqlUserRepository(session).save(unchanged, expected_version=2)

    with Session(migrated_db.engine) as session:
        reloaded = SqlUserRepository(session).get(user.id)
    assert reloaded is not None
    assert reloaded.credential is not None
    assert reloaded.credential.failed_attempts == 1


def test_duplicate_person_rolls_back_the_registration(migrated_db: MigratedDb) -> None:
    seed_org_person(migrated_db.engine)
    first = make_user()
    with Session(migrated_db.engine) as session, session.begin():
        SqlUserRepository(session).add(first)

    second = make_user()
    with pytest.raises(IntegrityError), Session(migrated_db.engine) as session, session.begin():
        SqlUserRepository(session).add(second)

    with Session(migrated_db.engine) as session:
        assert SqlUserRepository(session).get(second.id) is None
        count = session.execute(text("SELECT count(*) FROM users")).scalar_one()
    assert count == 1


def test_missing_user_and_session_are_none(migrated_db: MigratedDb) -> None:
    with Session(migrated_db.engine) as session:
        assert SqlUserRepository(session).get(uuid4()) is None
        assert SqlUserSessionRepository(session).get_by_token_hash("0" * 64) is None


def test_session_revoke_is_durable(migrated_db: MigratedDb) -> None:
    seed_org_person(migrated_db.engine)
    user = make_user()
    with Session(migrated_db.engine) as session, session.begin():
        SqlUserRepository(session).add(user)

    item = make_session(user.id)
    with Session(migrated_db.engine) as session, session.begin():
        SqlUserSessionRepository(session).add(item)

    item.revoke(NOW + timedelta(minutes=1))
    with Session(migrated_db.engine) as session, session.begin():
        SqlUserSessionRepository(session).revoke(item)

    with Session(migrated_db.engine) as session:
        repository = SqlUserSessionRepository(session)
        stored = repository.get_by_token_hash(item.token_hash)
        assert stored is not None
        assert stored.revoked_at == NOW + timedelta(minutes=1)
        with pytest.raises(InvalidTransition):
            repository.save(stored)


def test_two_aggregate_mutations_are_saved_once(migrated_db: MigratedDb) -> None:
    seed_org_person(migrated_db.engine)
    invited = User.invite(
        user_id=uuid4(),
        organization_id=ORG,
        person_id=PERSON,
        now=NOW,
    )
    with Session(migrated_db.engine) as session, session.begin():
        SqlUserRepository(session).add(invited)

    with Session(migrated_db.engine) as session:
        loaded = SqlUserRepository(session).get(invited.id)
    assert loaded is not None
    identity = AuthIdentity(
        id=uuid4(),
        organization_id=ORG,
        user_id=loaded.id,
        provider="local",
        issuer="staffloop",
        subject="two.mutations@example.invalid",
        email_at_provider="two.mutations@example.invalid",
        email_verified=True,
        created_at=NOW,
    )
    loaded.activate(identity=identity, now=NOW)
    loaded.set_credential(
        LocalCredential(user_id=loaded.id, password_hash=HASH, password_updated_at=NOW)
    )
    assert loaded.version == 3

    with Session(migrated_db.engine) as session, session.begin():
        SqlUserRepository(session).save(loaded, expected_version=1)

    with Session(migrated_db.engine) as session:
        reloaded = SqlUserRepository(session).get(invited.id)
    assert reloaded is not None
    assert reloaded.status is UserStatus.ACTIVE
    assert reloaded.version == 3
    assert reloaded.credential is not None


def test_revoke_then_save_is_rejected(migrated_db: MigratedDb) -> None:
    seed_org_person(migrated_db.engine)
    user = make_user()
    with Session(migrated_db.engine) as session, session.begin():
        SqlUserRepository(session).add(user)

    item = make_session(user.id)
    with Session(migrated_db.engine) as session, session.begin():
        SqlUserSessionRepository(session).add(item)

    item.revoke(NOW + timedelta(minutes=1))
    with Session(migrated_db.engine) as session:
        repository = SqlUserSessionRepository(session)
        with pytest.raises(InvalidTransition):
            repository.save(item)
        assert repository.get_by_token_hash(item.token_hash).revoked_at is None
        repository.revoke(item)
        repository.revoke(item)
        stored = repository.get_by_token_hash(item.token_hash)
        assert stored.revoked_at == NOW + timedelta(minutes=1)


def test_revoke_requires_a_pending_revocation(migrated_db: MigratedDb) -> None:
    seed_org_person(migrated_db.engine)
    user = make_user()
    with Session(migrated_db.engine) as session, session.begin():
        SqlUserRepository(session).add(user)

    item = make_session(user.id)
    with Session(migrated_db.engine) as session, session.begin():
        SqlUserSessionRepository(session).add(item)

    with Session(migrated_db.engine) as session:
        repository = SqlUserSessionRepository(session)
        with pytest.raises(InvariantViolation):
            repository.revoke(item)
        assert repository.get_by_token_hash(item.token_hash).revoked_at is None
