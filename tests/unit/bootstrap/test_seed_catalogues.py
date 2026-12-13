"""Seed catalogue consistency and the destructive-reset guard."""

from __future__ import annotations

from uuid import UUID

import pytest

from staffloop.bootstrap.seed.absences import ABSENCE_TYPE_IDS
from staffloop.bootstrap.seed.catalogues import (
    AUTH_PROVIDERS,
    LABELS,
    LOCALES,
    PERMISSIONS,
    REFERENCE_NAMESPACES,
    ROLE_SEEDS,
    assert_catalogue_is_consistent,
)
from staffloop.bootstrap.seed.personas import ASSIGNMENTS, PEOPLE, USERS
from staffloop.bootstrap.seed.runner import (
    DemoResetForbidden,
    demo_reset,
    ensure_demo_reset_allowed,
)
from staffloop.bootstrap.settings import Settings
from staffloop.domain.absences.absence_type import AbsenceCode
from staffloop.domain.administration.catalogue import PERMISSION_CODES
from staffloop.domain.platform.reference import (
    ReferenceCatalog,
    ReferenceLabel,
    missing_labels,
)

pytestmark = pytest.mark.unit


def test_catalogue_is_consistent_and_role_baselines_use_known_permissions() -> None:
    assert_catalogue_is_consistent()
    assert len(PERMISSIONS) == 41
    assert {row["code"] for row in PERMISSIONS} == set(PERMISSION_CODES)
    assert len(ROLE_SEEDS) == 6
    assert {role.code for role in ROLE_SEEDS} == {
        "employee",
        "manager",
        "director",
        "hr",
        "accountant",
        "owner",
    }
    assert sum(len(role.permission_codes) for role in ROLE_SEEDS) == 79
    for role in ROLE_SEEDS:
        assert role.permission_codes <= set(PERMISSION_CODES)


def test_locales_and_providers_match_the_canonical_demo_set() -> None:
    assert [row["code"] for row in LOCALES] == ["ru", "ro", "en"]
    assert len(AUTH_PROVIDERS) == 4
    assert {row["code"] for row in AUTH_PROVIDERS} == {"local", "oidc", "saml", "ldap"}


def test_every_label_is_complete_in_all_three_locales() -> None:
    namespaces: dict[str, set[str]] = {}
    for namespace, item, _, _, _ in LABELS:
        namespaces.setdefault(namespace, set()).add(item)
    assert {row["code"] for row in REFERENCE_NAMESPACES} == set(namespaces)

    catalog = ReferenceCatalog.from_labels(
        [
            ReferenceLabel(
                namespace_code=namespace,
                item_code=item,
                locale_code=locale,
                label=label,
            )
            for namespace, item, ru, ro, en in LABELS
            for locale, label in (("ru", ru), ("ro", ro), ("en", en))
        ]
    )
    assert not missing_labels(catalog, namespaces=namespaces, locale_codes={"ru", "ro", "en"})


def test_labels_use_the_glossary_terms() -> None:
    by_key = {(namespace, item): (ru, ro, en) for namespace, item, ru, ro, en in LABELS}
    assert by_key[("role", "employee")][1] == "Salariat"
    assert by_key[("role", "employee")][0] == "Сотрудник"
    assert by_key[("role", "hr")] == (
        "HR-специалист",
        "Specialist resurse umane",
        "HR specialist",
    )
    assert by_key[("role", "owner")][0] == "Собственник"
    assert by_key[("agent_scope", "employee")][1] == "Salariat"
    assert all("angajat" not in ro.lower() for _, _, _, ro, _ in LABELS)


def test_personas_are_synthetic_unique_and_role_assigned() -> None:
    assert len(PEOPLE) == 17
    assert len({person.email for person in PEOPLE}) == 17
    assert len(USERS) == 14
    assert {person.email for person in PEOPLE[14:]} == {
        "alexandru.ursu@example.invalid",
        "diana.popa@example.invalid",
        "mihai.gavril@example.invalid",
    }
    assert all(person.address.endswith("Exemplu 2 (synthetic)") for person in PEOPLE[14:])
    assert all(person.address.endswith("Exemplu 1 (synthetic)") for person in PEOPLE[:14])
    assert all(person.email.endswith("@example.invalid") for person in PEOPLE)
    assert {user.role_code for user in USERS} == {
        "employee",
        "manager",
        "director",
        "hr",
        "accountant",
        "owner",
    }
    assert len(ASSIGNMENTS) == 14
    hr = next(user for user in USERS if user.role_code == "hr")
    assert hr.status == "disabled"
    assert hr.deactivation_reason == "maternity_leave_delegation"
    manager_scopes = {user.scope_type for user in USERS if user.role_code == "manager"}
    assert manager_scopes == {"org_unit"}
    assert all(user.scope_id is not None for user in USERS if user.scope_type == "org_unit")


def test_demo_reset_guard_fails_closed() -> None:
    ensure_demo_reset_allowed(Settings(_env_file=None, demo_mode=True, app_env="dev"))
    with pytest.raises(DemoResetForbidden):
        ensure_demo_reset_allowed(Settings(_env_file=None, demo_mode=False, app_env="dev"))
    with pytest.raises(DemoResetForbidden):
        ensure_demo_reset_allowed(
            Settings(_env_file=None, demo_mode=True, app_env="prod", secret_key="prod-secret-key")
        )


def test_demo_reset_fails_closed_without_explicit_authorization() -> None:
    with pytest.raises(DemoResetForbidden):
        demo_reset(None)  # type: ignore[arg-type]


def test_absence_type_ids_are_explicit_and_stable() -> None:
    expected = {
        AbsenceCode.ANNUAL: UUID("0a000000-0000-4000-8000-000000000001"),
        AbsenceCode.SICK: UUID("0a000000-0000-4000-8000-000000000002"),
        AbsenceCode.UNPAID: UUID("0a000000-0000-4000-8000-000000000003"),
        AbsenceCode.MATERNITY: UUID("0a000000-0000-4000-8000-000000000004"),
        AbsenceCode.PARENTAL_PAID: UUID("0a000000-0000-4000-8000-000000000005"),
        AbsenceCode.PARENTAL_UNPAID: UUID("0a000000-0000-4000-8000-000000000006"),
        AbsenceCode.TIME_OFF: UUID("0a000000-0000-4000-8000-000000000007"),
    }
    assert expected == ABSENCE_TYPE_IDS
