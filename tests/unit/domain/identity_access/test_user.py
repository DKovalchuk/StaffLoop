"""User aggregate: identity linking, lifecycle, and credential ownership."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest

from staffloop.domain.identity_access.credential import LocalCredential
from staffloop.domain.identity_access.user import AuthIdentity, User, UserStatus
from staffloop.domain.shared.errors import InvalidTransition, InvariantViolation

pytestmark = pytest.mark.unit

NOW = datetime(2026, 6, 15, 9, 0, tzinfo=UTC)
ORG = uuid4()
PERSON = uuid4()


def identity(
    user_id: UUID,
    *,
    provider: str = "local",
    subject: str | None = None,
    email: str | None = "user@example.invalid",
) -> AuthIdentity:
    return AuthIdentity(
        id=uuid4(),
        organization_id=ORG,
        user_id=user_id,
        provider=provider,
        issuer="staffloop",
        subject=subject or (email or user_id.hex),
        email_at_provider=email,
        email_verified=True,
        created_at=NOW,
    )


def make_user(*, invited: bool = False, **overrides: object) -> User:
    user_id: UUID = overrides.pop("user_id", uuid4())  # type: ignore[assignment]
    if invited:
        values: dict[str, object] = {
            "user_id": user_id,
            "organization_id": ORG,
            "person_id": PERSON,
            "now": NOW,
            "preferred_locale": "ru",
            "is_demo": True,
        }
        values.update(overrides)
        return User.invite(**values)  # type: ignore[arg-type]

    values = {
        "user_id": user_id,
        "organization_id": ORG,
        "person_id": PERSON,
        "identity": identity(user_id),
        "now": NOW,
        "preferred_locale": "ru",
        "is_demo": True,
    }
    values.update(overrides)
    return User.register(**values)  # type: ignore[arg-type]


def credential(user_id: UUID) -> LocalCredential:
    return LocalCredential(
        user_id=user_id,
        password_hash="$argon2id$v=19$m=65536,t=3,p=4$c2FsdA$aGFzaA",
        password_updated_at=NOW,
    )


def test_registering_an_active_user_records_the_created_event() -> None:
    user = make_user()

    assert user.status is UserStatus.ACTIVE
    assert user.version == 1
    assert user.is_active
    assert user.identities[0].provider == "local"
    events = user.pull_events()
    assert [event.event_type for event in events] == ["user.created"]
    assert events[0].aggregate_id == user.id


def test_active_user_requires_at_least_one_identity() -> None:
    user_id = uuid4()
    with pytest.raises(InvariantViolation):
        User(
            id=user_id,
            organization_id=ORG,
            person_id=PERSON,
            status=UserStatus.ACTIVE,
            preferred_locale="ru",
            is_demo=True,
        )


def test_invited_user_activates_with_an_identity() -> None:
    user = make_user(invited=True)
    assert user.status is UserStatus.INVITED
    assert user.pull_events()

    user.activate(identity=identity(user.id), now=NOW)

    assert user.status is UserStatus.ACTIVE
    assert user.version == 2


def test_activation_requires_the_invited_status() -> None:
    user = make_user()
    with pytest.raises(InvalidTransition):
        user.activate(identity=identity(user.id), now=NOW)


def test_duplicate_provider_is_rejected() -> None:
    user = make_user()
    with pytest.raises(InvariantViolation):
        user.link_identity(identity(user.id, provider="local", subject="second"))


def test_identity_must_belong_to_the_user() -> None:
    with pytest.raises(InvariantViolation):
        make_user(identity=identity(uuid4()))


def test_disable_records_reason_and_event_and_blocks_login() -> None:
    user = make_user()
    user.pull_events()

    user.disable(reason="maternity_leave_delegation", now=NOW)

    assert user.status is UserStatus.DISABLED
    assert user.deactivated_at == NOW
    assert user.deactivation_reason == "maternity_leave_delegation"
    assert not user.is_active
    assert user.version == 2
    assert [event.event_type for event in user.pull_events()] == ["user.disabled"]
    with pytest.raises(InvalidTransition):
        user.record_login(NOW)


def test_enable_requires_a_disabled_user_and_an_identity() -> None:
    user = make_user()
    with pytest.raises(InvalidTransition):
        user.enable(now=NOW)

    user.disable(reason="test", now=NOW)
    user.pull_events()
    user.enable(now=NOW)

    assert user.status is UserStatus.ACTIVE
    assert user.deactivated_at is None
    assert user.deactivation_reason is None
    assert [event.event_type for event in user.pull_events()] == ["user.enabled"]


def test_invited_user_can_be_disabled() -> None:
    user = make_user(invited=True)
    user.disable(reason="invitation_expired", now=NOW)
    assert user.status is UserStatus.DISABLED


def test_credential_requires_a_local_identity() -> None:
    user_id = uuid4()
    user = make_user(user_id=user_id, identity=identity(user_id, provider="oidc"))
    with pytest.raises(InvariantViolation):
        user.set_credential(credential(user.id))


def test_credential_must_belong_to_the_user() -> None:
    user = make_user()
    with pytest.raises(InvariantViolation):
        user.set_credential(credential(uuid4()))


def test_local_identity_accepts_a_credential() -> None:
    user = make_user()
    item = credential(user.id)
    user.set_credential(item)
    assert user.credential == item


def test_preferred_locale_must_be_a_language_tag() -> None:
    with pytest.raises(InvariantViolation):
        make_user(preferred_locale="russian")


def test_disabled_status_requires_a_deactivation_instant() -> None:
    user_id = uuid4()
    with pytest.raises(InvariantViolation):
        User(
            id=user_id,
            organization_id=ORG,
            person_id=PERSON,
            status=UserStatus.DISABLED,
            preferred_locale="ru",
            is_demo=True,
            identities=(identity(user_id),),
        )
