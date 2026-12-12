"""Locale and reference-label persistence with fallback resolution."""

from __future__ import annotations

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from staffloop.domain.platform.reference import missing_labels
from staffloop.infrastructure.db.repositories.reference import SqlReferenceRepository
from tests.integration.support import MigratedDb

pytestmark = pytest.mark.integration


def seed_reference_data(engine: object) -> None:
    with engine.begin() as connection:  # type: ignore[attr-defined]
        connection.execute(
            text(
                "INSERT INTO reference_labels (namespace_code, item_code, locale_code, label) "
                "VALUES "
                "('role', 'manager', 'ru', 'Руководитель'), "
                "('role', 'manager', 'ro', 'Manager'), "
                "('role', 'manager', 'en', 'Manager'), "
                "('role', 'hr', 'en', 'HR'), "
                "('user_status', 'active', 'ru', 'Активен'), "
                "('user_status', 'active', 'ro', 'Activ'), "
                "('user_status', 'active', 'en', 'Active')"
            )
        )


def test_locale_catalog_and_label_fallback(migrated_db: MigratedDb) -> None:
    seed_reference_data(migrated_db.engine)

    with Session(migrated_db.engine) as session:
        repository = SqlReferenceRepository(session)
        locales = repository.locales()
        labels = repository.labels()
        role_labels = repository.labels("role")

    assert locales.chain("ru") == ("ru", "en")
    assert locales.chain("ro") == ("ro", "en")
    assert labels.label("role", "manager", "ru") == "Руководитель"
    assert labels.label("role", "hr", "ru") == "HR"
    assert labels.label("role", "unknown", "ru") == "unknown"
    assert role_labels.label("role", "manager", "ru") == "Руководитель"
    assert role_labels.label("user_status", "active", "ru") == "active"
    assert missing_labels(
        labels,
        namespaces={"role": {"manager", "hr"}, "user_status": {"active"}},
        locale_codes={"ru", "ro", "en"},
    ) == {("role", "hr", "ru"), ("role", "hr", "ro")}


def test_namespaces_round_trip(migrated_db: MigratedDb) -> None:
    seed_reference_data(migrated_db.engine)

    with Session(migrated_db.engine) as session:
        namespaces = SqlReferenceRepository(session).namespaces()

    by_code = {item.code: item.is_extensible for item in namespaces}
    assert by_code["role"] is True
    assert by_code["user_status"] is False
