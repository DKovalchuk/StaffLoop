"""Demo seed and destructive reset against a migrated PostgreSQL schema."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest
import yaml
from sqlalchemy import text
from sqlalchemy.orm import Session

from staffloop.bootstrap.seed.personas import (
    ASSIGNMENTS,
    AUTH_IDENTITIES,
    DOCS_UNIT_ID,
    FIN_UNIT_ID,
    ROLE_IDS,
    USERS_ROWS,
    user_id,
)
from staffloop.bootstrap.seed.runner import demo_reset, seed_all
from staffloop.domain.platform.reference import missing_labels
from staffloop.infrastructure.db.repositories.reference import SqlReferenceRepository
from tests.integration.support import MigratedDb

pytestmark = pytest.mark.integration


def count(engine: object, table: str) -> int:
    with engine.connect() as connection:  # type: ignore[attr-defined]
        return int(connection.execute(text(f"SELECT count(*) FROM {table}")).scalar_one())


def test_seed_loads_identity_rbac_and_reference_data(migrated_db: MigratedDb) -> None:
    report = seed_all(migrated_db.engine)

    assert report.version == "2.0.0"
    assert report.users == 14
    assert report.auth_identities == 14
    assert report.assignments == 14
    assert report.roles == 6
    assert report.permissions == 40
    assert report.role_permissions == 79
    assert report.reference_labels == 129

    assert count(migrated_db.engine, "organizations") == 1
    assert count(migrated_db.engine, "org_units") == 4
    assert count(migrated_db.engine, "people") == 14
    assert count(migrated_db.engine, "users") == 14
    assert count(migrated_db.engine, "auth_identities") == 14
    assert count(migrated_db.engine, "user_role_assignments") == 14
    assert count(migrated_db.engine, "roles") == 6
    assert count(migrated_db.engine, "permissions") == 40
    assert count(migrated_db.engine, "role_permissions") == 79
    assert count(migrated_db.engine, "reference_labels") == 129
    assert count(migrated_db.engine, "locales") == 3
    assert count(migrated_db.engine, "auth_providers") == 4

    with migrated_db.engine.connect() as connection:
        demo = connection.execute(
            text(
                "SELECT seed_version, clock_instant, anchor->>'seed_slice' AS seed_slice FROM demo_state"
            )
        ).one()
        hr = connection.execute(
            text("SELECT status, deactivated_at, deactivation_reason FROM users WHERE id = :id"),
            {"id": user_id(2)},
        ).one()
        director_role = connection.execute(
            text(
                "SELECT r.code, a.scope_type FROM user_role_assignments a "
                "JOIN roles r ON r.id = a.role_id WHERE a.user_id = :id"
            ),
            {"id": user_id(1)},
        ).one()
        manager_scope = connection.execute(
            text("SELECT scope_id FROM user_role_assignments WHERE user_id = :id"),
            {"id": user_id(4)},
        ).scalar_one()
        other_manager_scope = connection.execute(
            text("SELECT scope_id FROM user_role_assignments WHERE user_id = :id"),
            {"id": user_id(11)},
        ).scalar_one()

    assert demo.seed_version == "2.0.0"
    assert demo.clock_instant == datetime(2026, 6, 15, 6, 0, tzinfo=UTC)
    assert demo.seed_slice == "identity_rbac_reference"
    assert hr.status == "disabled"
    assert hr.deactivated_at is not None
    assert hr.deactivation_reason == "maternity_leave_delegation"
    assert director_role.code == "director"
    assert director_role.scope_type == "company"
    assert manager_scope == DOCS_UNIT_ID
    assert other_manager_scope == FIN_UNIT_ID


def test_seed_is_idempotent_and_preserves_the_demo_clock(migrated_db: MigratedDb) -> None:
    first = seed_all(migrated_db.engine)
    first_counts = {
        "users": count(migrated_db.engine, "users"),
        "identities": count(migrated_db.engine, "auth_identities"),
        "assignments": count(migrated_db.engine, "user_role_assignments"),
        "labels": count(migrated_db.engine, "reference_labels"),
    }

    with migrated_db.engine.begin() as connection:
        connection.execute(
            text("UPDATE demo_state SET clock_instant = :instant"),
            {"instant": datetime(2026, 1, 1, tzinfo=UTC)},
        )
        connection.execute(
            text(
                "DELETE FROM role_permissions WHERE role_id = :role "
                "AND permission_code = 'leave.request.decide'"
            ),
            {"role": ROLE_IDS["manager"]},
        )
        connection.execute(
            text(
                "INSERT INTO role_permissions (role_id, permission_code) VALUES "
                "(:role, 'calendar.read_company')"
            ),
            {"role": ROLE_IDS["manager"]},
        )

    second = seed_all(migrated_db.engine)

    assert second == first
    assert count(migrated_db.engine, "users") == first_counts["users"]
    assert count(migrated_db.engine, "auth_identities") == first_counts["identities"]
    assert count(migrated_db.engine, "user_role_assignments") == first_counts["assignments"]
    assert count(migrated_db.engine, "reference_labels") == first_counts["labels"]

    with migrated_db.engine.connect() as connection:
        clock = connection.execute(text("SELECT clock_instant FROM demo_state")).scalar_one()
        manager_codes = set(
            connection.execute(
                text("SELECT permission_code FROM role_permissions WHERE role_id = :role"),
                {"role": ROLE_IDS["manager"]},
            ).scalars()
        )
    assert clock == datetime(2026, 1, 1, tzinfo=UTC)
    assert "leave.request.decide" in manager_codes
    assert "calendar.read_company" not in manager_codes
    assert len(manager_codes) == 14


def test_demo_reset_restores_the_seed(migrated_db: MigratedDb) -> None:
    seed_all(migrated_db.engine)
    with migrated_db.engine.begin() as connection:
        connection.execute(
            text("UPDATE users SET status = 'disabled' WHERE id = :id"), {"id": user_id(3)}
        )
        connection.execute(
            text("INSERT INTO permissions (code, resource, action) VALUES ('x.y', 'x', 'y')")
        )

    demo_reset(migrated_db.engine, allowed=True)

    with migrated_db.engine.connect() as connection:
        status = connection.execute(
            text("SELECT status FROM users WHERE id = :id"), {"id": user_id(3)}
        ).scalar_one()
    assert status == "active"
    assert count(migrated_db.engine, "permissions") == 40


def test_reference_fallback_and_completeness(migrated_db: MigratedDb) -> None:
    seed_all(migrated_db.engine)
    with Session(migrated_db.engine) as session:
        repository = SqlReferenceRepository(session)
        labels = repository.labels()
        locales = repository.locales()

    assert locales.chain("ru") == ("ru", "en")
    assert labels.label("role", "manager", "ru") == "Руководитель"
    assert labels.label("role", "hr", "ru") == "Специалист по персоналу"
    assert labels.label("role", "owner", "ro") == "Proprietar"
    assert (
        missing_labels(
            labels,
            namespaces={
                "role": {"employee", "manager", "director", "hr", "accountant", "owner"},
                "user_status": {"invited", "active", "suspended", "disabled"},
                "delegation_reason": {
                    "maternity_leave",
                    "parental_leave",
                    "vacation",
                    "sick_leave",
                    "business_trip",
                    "other",
                },
            },
            locale_codes={"ru", "ro", "en"},
        )
        == set()
    )


def test_seed_sections_match_spec_06(migrated_db: MigratedDb) -> None:
    seed_all(migrated_db.engine)
    spec = yaml.safe_load((Path(__file__).resolve().parents[2] / "SPEC/06_SEED.yaml").read_text())
    spec_seed = spec["seed"]

    spec_users = {row["id"]: row for row in spec_seed["users"]}
    code_users = {str(row["id"]): row for row in USERS_ROWS}
    assert set(spec_users) == set(code_users)
    for identifier, row in spec_users.items():
        assert row["status"] == code_users[identifier]["status"]
        assert row["person_id"] == str(code_users[identifier]["person_id"])
        assert row["deactivation_reason"] == code_users[identifier]["deactivation_reason"]

    spec_identities = {row["id"]: row for row in spec_seed["auth_identities"]}
    code_identities = {str(row["id"]): row for row in AUTH_IDENTITIES}
    assert set(spec_identities) == set(code_identities)
    assert spec_identities["2a000000-0000-4000-8000-000000000001"]["subject"] == (
        "05000000-0000-4000-8000-000000000001"
    )
    assert (
        spec_identities["2a000000-0000-4000-8000-000000000001"]["email_at_provider"]
        == "andrei.rusu@example.invalid"
    )

    spec_assignments = {row["id"]: row for row in spec_seed["user_role_assignments"]}
    code_assignments = {str(row["id"]): row for row in ASSIGNMENTS}
    assert set(spec_assignments) == set(code_assignments)
    for identifier, row in spec_assignments.items():
        assert row["role_id"] == str(code_assignments[identifier]["role_id"])
        assert row["scope_type"] == code_assignments[identifier]["scope_type"]
