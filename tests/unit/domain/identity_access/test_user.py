"""User aggregate: identity linking, lifecycle, and credential ownership."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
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
    assert [event.event_type for event in user.pull_events()] == ["user.created"]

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


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("provider", "Local"),
        ("issuer", " "),
        ("subject", ""),
        ("email_at_provider", "not-an-email"),
    ],
)
def test_identity_fields_are_validated(field: str, value: str) -> None:
    user_id = uuid4()
    values = {
        "id": uuid4(),
        "organization_id": ORG,
        "user_id": user_id,
        "provider": "local",
        "issuer": "staffloop",
        "subject": "subject",
        "email_at_provider": "user@example.invalid",
        "created_at": NOW,
    }
    values[field] = value
    with pytest.raises(InvariantViolation):
        AuthIdentity(**values)  # type: ignore[arg-type]


def test_identity_requires_a_creation_instant() -> None:
    with pytest.raises(TypeError):
        AuthIdentity(  # type: ignore[call-arg]
            id=uuid4(),
            organization_id=ORG,
            user_id=uuid4(),
            provider="local",
            issuer="staffloop",
            subject="subject",
        )


def test_identity_creation_instant_must_be_aware() -> None:
    with pytest.raises(InvariantViolation):
        AuthIdentity(
            id=uuid4(),
            organization_id=ORG,
            user_id=uuid4(),
            provider="local",
            issuer="staffloop",
            subject="subject",
            created_at=datetime(2026, 6, 15, 9, 0),
        )


def test_identity_organization_must_match_the_user() -> None:
    user_id = uuid4()
    foreign = AuthIdentity(
        id=uuid4(),
        organization_id=uuid4(),
        user_id=user_id,
        provider="local",
        issuer="staffloop",
        subject="subject",
        created_at=NOW,
    )
    with pytest.raises(InvariantViolation):
        make_user(user_id=user_id, identity=foreign)


def test_active_user_cannot_have_a_deactivation_instant() -> None:
    user_id = uuid4()
    with pytest.raises(InvariantViolation):
        User(
            id=user_id,
            organization_id=ORG,
            person_id=PERSON,
            status=UserStatus.ACTIVE,
            identities=(identity(user_id),),
            deactivated_at=NOW,
        )


def test_invited_status_rejects_a_deactivation_instant() -> None:
    with pytest.raises(InvariantViolation):
        User(
            id=uuid4(),
            organization_id=ORG,
            person_id=PERSON,
            status=UserStatus.INVITED,
            deactivated_at=datetime(2026, 6, 15, 9, 0),
        )


def test_credential_construction_checks_owner_and_local_identity() -> None:
    user_id = uuid4()
    with pytest.raises(InvariantViolation):
        User(
            id=user_id,
            organization_id=ORG,
            person_id=PERSON,
            status=UserStatus.ACTIVE,
            identities=(identity(user_id),),
            credential=credential(uuid4()),
        )

    oidc = AuthIdentity(
        id=uuid4(),
        organization_id=ORG,
        user_id=user_id,
        provider="oidc",
        issuer="corporate",
        subject="subject",
        created_at=NOW,
    )
    with pytest.raises(InvariantViolation):
        User(
            id=user_id,
            organization_id=ORG,
            person_id=PERSON,
            status=UserStatus.ACTIVE,
            identities=(oidc,),
            credential=credential(user_id),
        )


def test_activation_rejects_foreign_and_duplicate_identities() -> None:
    user = make_user(invited=True)
    with pytest.raises(InvariantViolation):
        user.activate(identity=identity(uuid4()), now=NOW)

    foreign_org = AuthIdentity(
        id=uuid4(),
        organization_id=uuid4(),
        user_id=user.id,
        provider="local",
        issuer="staffloop",
        subject="subject",
        created_at=NOW,
    )
    with pytest.raises(InvariantViolation):
        user.activate(identity=foreign_org, now=NOW)

    invited = User(
        id=user.id,
        organization_id=ORG,
        person_id=PERSON,
        status=UserStatus.INVITED,
        identities=(identity(user.id),),
    )
    with pytest.raises(InvariantViolation):
        invited.activate(identity=identity(user.id), now=NOW)


def test_link_identity_extends_a_non_disabled_user() -> None:
    user = make_user()
    oidc = AuthIdentity(
        id=uuid4(),
        organization_id=ORG,
        user_id=user.id,
        provider="oidc",
        issuer="corporate",
        subject="subject",
        created_at=NOW,
    )
    user.link_identity(oidc)
    assert {item.provider for item in user.identities} == {"local", "oidc"}
    assert user.version == 2


def test_link_identity_rejects_disabled_foreign_and_duplicate() -> None:
    disabled = make_user()
    disabled.disable(reason="test", now=NOW)
    with pytest.raises(InvalidTransition):
        disabled.link_identity(identity(disabled.id, provider="oidc"))

    user = make_user()
    with pytest.raises(InvariantViolation):
        user.link_identity(identity(uuid4(), provider="oidc"))
    foreign = AuthIdentity(
        id=uuid4(),
        organization_id=uuid4(),
        user_id=user.id,
        provider="oidc",
        issuer="corporate",
        subject="subject",
        created_at=NOW,
    )
    with pytest.raises(InvariantViolation):
        user.link_identity(foreign)
    with pytest.raises(InvariantViolation):
        user.link_identity(identity(user.id))


def test_record_login_records_the_instant_without_bumping_the_version() -> None:
    user = make_user()
    user.record_login(NOW)
    assert user.last_login_at == NOW
    assert user.version == 2


def test_record_login_rejects_naive_instants() -> None:
    user = make_user()
    with pytest.raises(InvariantViolation):
        user.record_login(datetime(2026, 6, 15, 9, 0))


def test_disable_rejects_a_second_disable_and_naive_instants() -> None:
    user = make_user()
    with pytest.raises(InvariantViolation):
        user.disable(reason="test", now=datetime(2026, 6, 15, 9, 0))
    user.disable(reason="test", now=NOW)
    with pytest.raises(InvalidTransition):
        user.disable(reason="again", now=NOW)


def test_enable_requires_an_identity() -> None:
    user = make_user(invited=True)
    user.disable(reason="invitation_expired", now=NOW)
    with pytest.raises(InvariantViolation):
        user.enable(now=NOW)


def test_enable_rejects_a_naive_instant_before_mutation() -> None:
    user = make_user()
    user.disable(reason="test", now=NOW)
    with pytest.raises(InvariantViolation):
        user.enable(now=datetime(2026, 6, 15, 10, 0))
    assert user.status is UserStatus.DISABLED
    assert user.deactivated_at == NOW


def test_credential_failures_are_aggregate_mutations() -> None:
    user = make_user()
    with pytest.raises(InvariantViolation):
        user.record_credential_failure(NOW, max_attempts=5, lock_for=timedelta(minutes=15))

    user.set_credential(credential(user.id))
    user.record_credential_failure(NOW, max_attempts=5, lock_for=timedelta(minutes=15))
    assert user.credential is not None
    assert user.credential.failed_attempts == 1
    assert user.version == 3

    user.clear_credential_failures()
    assert user.credential.failed_attempts == 0
    assert user.version == 4


def test_repr_hides_identity_and_credential_secrets() -> None:
    user = make_user()
    user.set_credential(credential(user.id))
    rendered = repr(user)
    assert "user@example.invalid" not in rendered
    assert "$argon2id$" not in rendered
    assert "identities=" not in rendered
    assert "credential=" not in rendered

    identity_rendered = repr(user.identities[0])
    assert "user@example.invalid" not in identity_rendered
    assert "subject=" not in identity_rendered
    assert "email_at_provider=" not in identity_rendered


def test_reconstitute_preserves_state_without_events() -> None:
    user = make_user()
    restored = User.reconstitute(
        id=user.id,
        version=user.version,
        organization_id=user.organization_id,
        person_id=user.person_id,
        status=user.status,
        preferred_locale=user.preferred_locale,
        is_demo=user.is_demo,
        identities=user.identities,
    )
    assert restored.id == user.id
    assert not restored.has_events
