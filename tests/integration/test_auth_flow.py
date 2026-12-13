"""Authentication and session behaviour at the API/application boundary (AC-06, AC-09)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from staffloop.application.identity.authenticate import DisableUser, PasswordLogin
from staffloop.application.ports.identity import AuthenticationFailed
from staffloop.bootstrap.app import create_app
from staffloop.bootstrap.seed import seed_all
from staffloop.bootstrap.seed.personas import user_id
from staffloop.bootstrap.settings import Settings
from staffloop.core.clock import FixedClock
from staffloop.domain.identity_access.credential import LocalCredential
from staffloop.domain.identity_access.session import UserSession
from staffloop.infrastructure.db.repositories.user import (
    SqlUserRepository,
    SqlUserSessionRepository,
)
from staffloop.infrastructure.db.uow import SqlUnitOfWorkFactory
from staffloop.infrastructure.security.passwords import Argon2idPasswordHasher
from staffloop.infrastructure.security.providers import LocalPasswordIdentityProvider
from staffloop.infrastructure.security.sessions import SignedSessionTokenCodec
from tests.integration.support import MigratedDb

pytestmark = pytest.mark.integration

DEMO_INSTANT = datetime(2026, 6, 15, 9, 0, tzinfo=ZoneInfo("Europe/Chisinau"))
EMPLOYEE = 3
HR = 2
OWNER = 14
SECRET = "test-secret-key"
LOW_COST = Argon2idPasswordHasher(time_cost=1, memory_cost=8 * 1024, parallelism=1)
DEFAULT_HASHER = Argon2idPasswordHasher()


def database_url(engine: object) -> str:
    return engine.url.render_as_string(hide_password=False)  # type: ignore[attr-defined]


def api_client(
    migrated_db: MigratedDb, *, demo_mode: bool = True, base_url: str = "http://testserver"
) -> TestClient:
    settings = Settings(
        _env_file=None,
        app_env="test",
        secret_key=SECRET,
        database_url=database_url(migrated_db.engine),
        demo_mode=demo_mode,
        offline=True,
    )
    app = create_app(settings)
    app.state.clock = FixedClock(DEMO_INSTANT)
    return TestClient(app, base_url=base_url)


@pytest.fixture
def seeded(migrated_db: MigratedDb) -> MigratedDb:
    seed_all(migrated_db.engine)
    return migrated_db


@pytest.fixture
def client(seeded: MigratedDb) -> TestClient:
    with api_client(seeded) as test_client:
        yield test_client


def set_password(
    engine: object, index: int, password: str, *, hasher: Argon2idPasswordHasher = LOW_COST
) -> None:
    with Session(engine) as session, session.begin():  # type: ignore[arg-type]
        repository = SqlUserRepository(session)
        user = repository.get(user_id(index))
        assert user is not None
        user.set_credential(
            LocalCredential(
                user_id=user.id,
                password_hash=hasher.hash(password),
                password_updated_at=DEMO_INSTANT,
            )
        )
        repository.save(user, expected_version=0)


def seed_session(
    engine: object, *, index: int, token_codec: SignedSessionTokenCodec, now: datetime
) -> str:
    issued = token_codec.issue()
    with Session(engine) as session, session.begin():  # type: ignore[arg-type]
        SqlUserSessionRepository(session).add(
            UserSession(
                id=uuid4(),
                user_id=user_id(index),
                token_hash=issued.token_hash,
                csrf_hash=issued.csrf_hash,
                created_at=now,
                idle_expires_at=now + timedelta(minutes=30),
                absolute_expires_at=now + timedelta(hours=8),
            )
        )
    return issued.cookie_value


def test_password_login_me_and_logout_with_csrf(seeded: MigratedDb) -> None:
    set_password(seeded.engine, EMPLOYEE, "correct horse battery")
    with api_client(seeded) as client:
        response = client.post(
            "/api/v1/auth/login",
            json={
                "mode": "password",
                "email": "cristina.borta@example.invalid",
                "password": "correct horse battery",
            },
        )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["user"]["id"] == str(user_id(EMPLOYEE))
    assert body["user"]["role"] == "employee"
    assert body["csrf_token"]
    assert body["demo_mode"] is False
    cookie_header = response.headers["set-cookie"].lower()
    assert "httponly" in cookie_header
    assert "samesite=lax" in cookie_header
    assert "path=/" in cookie_header

    with api_client(seeded) as client:
        login = client.post(
            "/api/v1/auth/login",
            json={
                "mode": "password",
                "email": "cristina.borta@example.invalid",
                "password": "correct horse battery",
            },
        )
        csrf = login.json()["csrf_token"]
        me = client.get("/api/v1/me")
        assert me.status_code == 200, me.text
        assert me.json()["csrf_token"] == csrf
        assert me.json()["user"]["active"] is True

        missing = client.post("/api/v1/auth/logout")
        assert missing.status_code == 403
        assert missing.json()["code"] == "csrf_failed"

        logout = client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": csrf})
        assert logout.status_code == 204
        assert client.get("/api/v1/me").status_code == 401


def test_wrong_password_and_unknown_user_are_indistinguishable(seeded: MigratedDb) -> None:
    set_password(seeded.engine, EMPLOYEE, "correct horse battery")
    with api_client(seeded) as client:
        wrong = client.post(
            "/api/v1/auth/login",
            json={
                "mode": "password",
                "email": "cristina.borta@example.invalid",
                "password": "nope",
            },
        )
        unknown = client.post(
            "/api/v1/auth/login",
            json={"mode": "password", "email": "nobody@example.invalid", "password": "nope"},
        )
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json()["code"] == unknown.json()["code"] == "invalid_credentials"
    assert "set-cookie" not in {key.lower() for key in wrong.headers}


def test_disabled_hr_cannot_login_or_use_an_old_session(seeded: MigratedDb) -> None:
    tokens = SignedSessionTokenCodec(SECRET)
    # Demo sessions follow real time (the virtual clock can jump), so seed a live session.
    old_cookie = seed_session(seeded.engine, index=HR, token_codec=tokens, now=datetime.now(UTC))
    with api_client(seeded) as client:
        demo = client.post(
            "/api/v1/auth/login",
            json={"mode": "demo", "user_id": str(user_id(HR))},
        )
        assert demo.status_code == 403
        assert demo.json()["code"] == "user_disabled"

        client.cookies.set("sl_session", old_cookie)
        session_use = client.get("/api/v1/me")
        assert session_use.status_code == 403
        assert session_use.json()["code"] == "user_disabled"

    with seeded.engine.connect() as connection:  # type: ignore[attr-defined]
        revoked = connection.execute(
            text("SELECT revoked_at FROM user_sessions WHERE user_id = :user"),
            {"user": user_id(HR)},
        ).scalar_one()
    assert revoked is not None


def test_five_failures_lock_the_account_and_a_successful_login_rehashes(
    seeded: MigratedDb,
) -> None:
    set_password(seeded.engine, EMPLOYEE, "correct horse battery", hasher=LOW_COST)
    factory = SqlUnitOfWorkFactory(seeded.engine)  # type: ignore[arg-type]
    tokens = SignedSessionTokenCodec(SECRET)
    login = PasswordLogin(
        factory,
        provider=LocalPasswordIdentityProvider(DEFAULT_HASHER),
        tokens=tokens,
        max_attempts=5,
        lock_for=timedelta(minutes=15),
    )

    for _ in range(5):
        with pytest.raises(AuthenticationFailed):
            login.execute(
                email="cristina.borta@example.invalid",
                password="wrong",
                now=DEMO_INSTANT,
            )
    with pytest.raises(AuthenticationFailed):
        login.execute(
            email="cristina.borta@example.invalid",
            password="correct horse battery",
            now=DEMO_INSTANT,
        )

    with pytest.raises(AuthenticationFailed):
        login.execute(
            email="cristina.borta@example.invalid",
            password="wrong",
            now=DEMO_INSTANT + timedelta(minutes=16),
        )
    result = login.execute(
        email="cristina.borta@example.invalid",
        password="correct horse battery",
        now=DEMO_INSTANT + timedelta(minutes=17),
    )
    assert result.profile.user_id == user_id(EMPLOYEE)

    with Session(seeded.engine) as session:  # type: ignore[arg-type]
        credential = SqlUserRepository(session).get(user_id(EMPLOYEE))
    assert credential is not None
    assert credential.credential is not None
    assert not DEFAULT_HASHER.needs_rehash(credential.credential.password_hash)


def test_session_expiry_and_disable_revocation(seeded: MigratedDb) -> None:
    set_password(seeded.engine, EMPLOYEE, "correct horse battery")
    tokens = SignedSessionTokenCodec(SECRET)
    with api_client(seeded) as client:
        expired_cookie = seed_session(
            seeded.engine,
            index=EMPLOYEE,
            token_codec=tokens,
            now=DEMO_INSTANT - timedelta(hours=3),
        )
        client.cookies.set("sl_session", expired_cookie)
        expired = client.get("/api/v1/me")
        assert expired.status_code == 401
        assert expired.json()["code"] == "session_expired"

    with api_client(seeded) as client:
        login = client.post(
            "/api/v1/auth/login",
            json={
                "mode": "password",
                "email": "cristina.borta@example.invalid",
                "password": "correct horse battery",
            },
        )
        assert login.status_code == 200
        revoked = DisableUser(SqlUnitOfWorkFactory(seeded.engine)).execute(  # type: ignore[arg-type]
            user_id=user_id(EMPLOYEE),
            actor_user_id=user_id(OWNER),
            reason="test",
            now=DEMO_INSTANT,
        )
        assert revoked == 2
        denied = client.get("/api/v1/me")
        assert denied.status_code == 401
        assert denied.json()["code"] == "session_expired"


def test_demo_login_is_hidden_when_demo_mode_is_off(seeded: MigratedDb) -> None:
    with api_client(seeded, demo_mode=False) as client:
        response = client.post(
            "/api/v1/auth/login",
            json={"mode": "demo", "user_id": str(user_id(EMPLOYEE))},
        )
    assert response.status_code == 404
    assert response.json()["code"] == "demo_mode_disabled"


def test_csrf_origin_mismatch_is_rejected(seeded: MigratedDb) -> None:
    with api_client(seeded) as client:
        login = client.post(
            "/api/v1/auth/login",
            json={"mode": "demo", "user_id": str(user_id(EMPLOYEE))},
        )
        csrf = login.json()["csrf_token"]
        denied = client.post(
            "/api/v1/auth/logout",
            headers={"X-CSRF-Token": csrf, "Origin": "http://evil.example"},
        )
    assert denied.status_code == 403
    assert denied.json()["code"] == "csrf_failed"


def test_delegated_director_sees_hr_scope_in_me(seeded: MigratedDb) -> None:
    with api_client(seeded) as client:
        login = client.post(
            "/api/v1/auth/login",
            json={"mode": "demo", "user_id": str(user_id(1))},
        )
        assert login.status_code == 200
        me = client.get("/api/v1/me")
    assert me.status_code == 200, me.text
    body = me.json()
    assert "hr" in body["user"]["scopes"]
    assert any(item["delegator_user_id"] == str(user_id(HR)) for item in body["delegated_from"])
    assert body["delegations"] == []


def test_login_rotates_the_previous_session(seeded: MigratedDb) -> None:
    set_password(seeded.engine, EMPLOYEE, "correct horse battery")
    payload = {
        "mode": "password",
        "email": "cristina.borta@example.invalid",
        "password": "correct horse battery",
    }
    with api_client(seeded) as client:
        first = client.post("/api/v1/auth/login", json=payload)
        assert first.status_code == 200
        second = client.post("/api/v1/auth/login", json=payload)
        assert second.status_code == 200
        me = client.get("/api/v1/me")
    assert me.status_code == 200
    with seeded.engine.connect() as connection:  # type: ignore[attr-defined]
        active = connection.execute(
            text("SELECT count(*) FROM user_sessions WHERE user_id = :user AND revoked_at IS NULL"),
            {"user": user_id(EMPLOYEE)},
        ).scalar_one()
    assert active == 1


def test_cookie_is_secure_when_served_over_https(seeded: MigratedDb) -> None:
    with api_client(seeded, base_url="https://testserver") as client:
        response = client.post(
            "/api/v1/auth/login",
            json={"mode": "demo", "user_id": str(user_id(EMPLOYEE))},
        )
    assert response.status_code == 200
    assert "secure" in response.headers["set-cookie"].lower()


def test_me_reports_a_null_role_for_a_roleless_principal(seeded: MigratedDb) -> None:
    roless_user = UUID("05000000-0000-4000-8000-000000000099")
    person = UUID("04000000-0000-4000-8000-000000000099")
    with seeded.engine.begin() as connection:  # type: ignore[attr-defined]
        connection.execute(
            text(
                "INSERT INTO people (id, organization_id, first_name, last_name, locale) "
                "VALUES (:person, :org, 'Roleless', 'User', 'ru')"
            ),
            {"person": person, "org": "01000000-0000-4000-8000-000000000001"},
        )
        connection.execute(
            text(
                "INSERT INTO users (id, organization_id, person_id, status) "
                "VALUES (:user, :org, :person, 'active')"
            ),
            {
                "user": roless_user,
                "org": "01000000-0000-4000-8000-000000000001",
                "person": person,
            },
        )
        connection.execute(
            text(
                "INSERT INTO auth_identities "
                "(id, organization_id, user_id, provider, issuer, subject, email_at_provider, "
                " email_verified) "
                "VALUES (:id, :org, :user, 'local', 'staffloop', :subject, "
                " 'roleless@example.invalid', true)"
            ),
            {
                "id": uuid4(),
                "org": "01000000-0000-4000-8000-000000000001",
                "user": roless_user,
                "subject": str(roless_user),
            },
        )
    with api_client(seeded) as client:
        login = client.post(
            "/api/v1/auth/login", json={"mode": "demo", "user_id": str(roless_user)}
        )
        assert login.status_code == 200, login.text
        me = client.get("/api/v1/me")
    assert me.status_code == 200, me.text
    assert me.json()["user"]["role"] is None


def test_logout_is_204_for_an_invalid_or_expired_session(seeded: MigratedDb) -> None:
    tokens = SignedSessionTokenCodec(SECRET)
    expired_cookie = seed_session(
        seeded.engine,
        index=EMPLOYEE,
        token_codec=tokens,
        now=DEMO_INSTANT - timedelta(hours=3),
    )
    with api_client(seeded) as client:
        no_cookie = client.post("/api/v1/auth/logout")
        assert no_cookie.status_code == 204

        client.cookies.set("sl_session", expired_cookie)
        expired = client.post("/api/v1/auth/logout")
        assert expired.status_code == 204

        forged = client.post("/api/v1/auth/logout", cookies={"sl_session": "not-a-signed-cookie"})
        assert forged.status_code == 204


def test_login_is_rate_limited_per_ip(seeded: MigratedDb) -> None:
    with api_client(seeded) as client:
        for attempt in range(5):
            response = client.post(
                "/api/v1/auth/login",
                json={
                    "mode": "password",
                    "email": f"unknown{attempt}@example.invalid",
                    "password": "nope",
                },
            )
            assert response.status_code == 401, response.text
        limited = client.post(
            "/api/v1/auth/login",
            json={"mode": "password", "email": "unknown6@example.invalid", "password": "nope"},
        )
    assert limited.status_code == 429
    assert limited.json()["code"] == "rate_limited"
    assert int(limited.headers["Retry-After"]) >= 1


def test_demo_role_switcher_is_not_rate_limited(seeded: MigratedDb) -> None:
    with api_client(seeded) as client:
        for index in (3, 4, 5, 6, 7, 8):
            response = client.post(
                "/api/v1/auth/login", json={"mode": "demo", "user_id": str(user_id(index))}
            )
            assert response.status_code == 200, (index, response.text)
