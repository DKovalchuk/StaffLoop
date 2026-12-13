"""Demo seed and destructive reset against a migrated PostgreSQL schema."""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

import pytest
import yaml
from sqlalchemy import insert, text
from sqlalchemy.orm import Session

from staffloop.bootstrap.seed.absences import (
    absence_type_rows,
    accrual_rule_rows,
)
from staffloop.bootstrap.seed.personas import (
    ASSIGNMENTS,
    AUTH_IDENTITIES,
    DOCS_UNIT_ID,
    FIN_UNIT_ID,
    MGMT_UNIT_ID,
    ORG_ID,
    ROLE_IDS,
    TECH_UNIT_ID,
    USERS_ROWS,
    person_id,
    user_id,
)
from staffloop.bootstrap.seed.runner import demo_reset, seed_all
from staffloop.domain.absences.absence_type import ABSENCE_TYPES, AbsenceCode
from staffloop.domain.platform.reference import missing_labels
from staffloop.infrastructure.db.repositories.reference import SqlReferenceRepository
from staffloop.infrastructure.db.tables.absences import (
    absence_types,
    absences,
    accrual_rules,
    leave_balances,
)
from staffloop.infrastructure.db.tables.documents import document_templates, documents
from staffloop.infrastructure.db.tables.hiring import candidates, interviews, requisitions
from staffloop.infrastructure.db.tables.identity_access import (
    org_units,
    organizations,
    people,
    users,
)
from staffloop.infrastructure.db.tables.people import (
    employees,
    employment_contracts,
    positions,
    work_schedules,
)
from staffloop.infrastructure.db.tables.requests import approval_policies, approvals, requests
from staffloop.infrastructure.db.tables.scheduling import blackout_periods, coverage_requirements
from tests.integration.support import MigratedDb

pytestmark = pytest.mark.integration


def count(engine: object, table: str) -> int:
    with engine.connect() as connection:  # type: ignore[attr-defined]
        return int(connection.execute(text(f"SELECT count(*) FROM {table}")).scalar_one())


def test_seed_loads_identity_rbac_and_reference_data(migrated_db: MigratedDb) -> None:
    report = seed_all(migrated_db.engine)

    assert report.version == "2.3.0"
    assert report.users == 14
    assert report.auth_identities == 14
    assert report.assignments == 14
    assert report.roles == 6
    assert report.permissions == 41
    assert report.role_permissions == 79
    assert report.reference_labels == 129
    assert report.absence_types == 7
    assert report.accrual_rules == 3
    assert report.delegation_rules == 1

    assert count(migrated_db.engine, "organizations") == 1
    assert count(migrated_db.engine, "org_units") == 5
    assert count(migrated_db.engine, "people") == 17
    assert count(migrated_db.engine, "users") == 14
    assert count(migrated_db.engine, "auth_identities") == 14
    assert count(migrated_db.engine, "user_role_assignments") == 14
    assert count(migrated_db.engine, "roles") == 6
    assert count(migrated_db.engine, "permissions") == 41
    assert count(migrated_db.engine, "role_permissions") == 79
    assert count(migrated_db.engine, "reference_labels") == 129
    assert count(migrated_db.engine, "locales") == 3
    assert count(migrated_db.engine, "auth_providers") == 4
    assert count(migrated_db.engine, "absence_types") == 7
    assert count(migrated_db.engine, "accrual_rules") == 3
    assert count(migrated_db.engine, "delegation_rules") == 1
    assert count(migrated_db.engine, "policy_rules") == 25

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
        delegation = connection.execute(
            text(
                "SELECT delegator_user_id, delegate_user_id, scope, reason_code, "
                "starts_at, ends_at FROM delegation_rules"
            )
        ).one()
        maternity_verify = connection.execute(
            text("SELECT verify FROM absence_types WHERE code = 'maternity'")
        ).scalar_one()
        technology = connection.execute(
            text("SELECT id, parent_id, name, unit_type, path FROM org_units WHERE code = 'TECH'")
        ).one()

    assert demo.seed_version == "2.3.0"
    assert demo.clock_instant == datetime(2026, 6, 15, 6, 0, tzinfo=UTC)
    assert demo.seed_slice == "identity_rbac_employment_absences_hiring"
    assert hr.status == "disabled"
    assert hr.deactivated_at is not None
    assert hr.deactivation_reason == "maternity_leave_delegation"
    assert director_role.code == "director"
    assert director_role.scope_type == "company"
    assert manager_scope == DOCS_UNIT_ID
    assert other_manager_scope == FIN_UNIT_ID
    assert delegation.delegator_user_id == user_id(2)
    assert delegation.delegate_user_id == user_id(1)
    assert delegation.scope == "all"
    assert delegation.reason_code == "maternity_leave"
    assert delegation.starts_at == datetime(2026, 4, 1, 21, 0, tzinfo=UTC)
    assert maternity_verify is True
    assert technology.id == TECH_UNIT_ID
    assert technology.parent_id == MGMT_UNIT_ID
    assert technology.name == "Technology"
    assert technology.unit_type == "department"
    assert technology.path == f"/{MGMT_UNIT_ID}/{TECH_UNIT_ID}/"


def test_seed_is_idempotent_and_preserves_the_demo_clock(migrated_db: MigratedDb) -> None:
    first = seed_all(migrated_db.engine)
    first_counts = {
        "users": count(migrated_db.engine, "users"),
        "identities": count(migrated_db.engine, "auth_identities"),
        "assignments": count(migrated_db.engine, "user_role_assignments"),
        "labels": count(migrated_db.engine, "reference_labels"),
        "absence_types": count(migrated_db.engine, "absence_types"),
        "accrual_rules": count(migrated_db.engine, "accrual_rules"),
        "delegation_rules": count(migrated_db.engine, "delegation_rules"),
        "work_schedules": count(migrated_db.engine, "work_schedules"),
        "positions": count(migrated_db.engine, "positions"),
        "employees": count(migrated_db.engine, "employees"),
        "employment_contracts": count(migrated_db.engine, "employment_contracts"),
        "leave_balances": count(migrated_db.engine, "leave_balances"),
        "coverage_requirements": count(migrated_db.engine, "coverage_requirements"),
        "blackout_periods": count(migrated_db.engine, "blackout_periods"),
        "approval_policies": count(migrated_db.engine, "approval_policies"),
        "requests": count(migrated_db.engine, "requests"),
        "approvals": count(migrated_db.engine, "approvals"),
        "document_templates": count(migrated_db.engine, "document_templates"),
        "documents": count(migrated_db.engine, "documents"),
        "absences": count(migrated_db.engine, "absences"),
        "requisitions": count(migrated_db.engine, "requisitions"),
        "candidates": count(migrated_db.engine, "candidates"),
        "interviews": count(migrated_db.engine, "interviews"),
        "scorecards": count(migrated_db.engine, "scorecards"),
        "notice_rules": count(migrated_db.engine, "notice_rules"),
        "compensation_rules": count(migrated_db.engine, "compensation_rules"),
        "offboarding_cases": count(migrated_db.engine, "offboarding_cases"),
        "lifecycle_tasks": count(migrated_db.engine, "lifecycle_tasks"),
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
    assert count(migrated_db.engine, "absence_types") == first_counts["absence_types"]
    assert count(migrated_db.engine, "accrual_rules") == first_counts["accrual_rules"]
    assert count(migrated_db.engine, "delegation_rules") == first_counts["delegation_rules"]
    assert count(migrated_db.engine, "work_schedules") == first_counts["work_schedules"]
    assert count(migrated_db.engine, "positions") == first_counts["positions"]
    assert count(migrated_db.engine, "employees") == first_counts["employees"]
    assert count(migrated_db.engine, "employment_contracts") == first_counts["employment_contracts"]
    assert count(migrated_db.engine, "leave_balances") == first_counts["leave_balances"]
    assert (
        count(migrated_db.engine, "coverage_requirements") == first_counts["coverage_requirements"]
    )
    assert count(migrated_db.engine, "blackout_periods") == first_counts["blackout_periods"]
    assert count(migrated_db.engine, "approval_policies") == first_counts["approval_policies"]
    assert count(migrated_db.engine, "requests") == first_counts["requests"]
    assert count(migrated_db.engine, "approvals") == first_counts["approvals"]
    assert count(migrated_db.engine, "document_templates") == first_counts["document_templates"]
    assert count(migrated_db.engine, "documents") == first_counts["documents"]
    assert count(migrated_db.engine, "absences") == first_counts["absences"]
    assert count(migrated_db.engine, "requisitions") == first_counts["requisitions"]
    assert count(migrated_db.engine, "candidates") == first_counts["candidates"]
    assert count(migrated_db.engine, "interviews") == first_counts["interviews"]
    assert count(migrated_db.engine, "scorecards") == first_counts["scorecards"]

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
        connection.execute(
            text("UPDATE work_schedules SET is_active = false WHERE code = 'SCH-STD-5-2'")
        )
        connection.execute(text("DELETE FROM positions WHERE code = 'POS-013'"))
        connection.execute(
            text(
                "INSERT INTO candidates "
                "(id, organization_id, requisition_id, first_name, last_name, email, status, applied_at) "
                "VALUES (:id, :org, :req, 'Extra', 'Person', 'extra@example.invalid', "
                "'screening', :applied)"
            ),
            {
                "id": uuid4(),
                "org": ORG_ID,
                "req": "18000000-0000-4000-8000-000000000001",
                "applied": datetime(2026, 6, 1, tzinfo=UTC),
            },
        )

    demo_reset(migrated_db.engine, allowed=True)

    with migrated_db.engine.connect() as connection:
        status = connection.execute(
            text("SELECT status FROM users WHERE id = :id"), {"id": user_id(3)}
        ).scalar_one()
        version = connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
    assert status == "active"
    assert version == "0008"
    assert count(migrated_db.engine, "permissions") == 41
    assert count(migrated_db.engine, "locales") == 3
    assert count(migrated_db.engine, "auth_providers") == 4
    assert count(migrated_db.engine, "delegation_scopes") == 7
    assert count(migrated_db.engine, "delegation_reasons") == 6
    assert count(migrated_db.engine, "document_families") == 4
    assert count(migrated_db.engine, "document_order_types") == 4
    assert count(migrated_db.engine, "export_kinds") == 2
    assert count(migrated_db.engine, "pay_codes") == 9
    assert count(migrated_db.engine, "reference_namespaces") >= 40
    assert count(migrated_db.engine, "absence_types") == 7
    assert count(migrated_db.engine, "accrual_rules") == 3
    assert count(migrated_db.engine, "delegation_rules") == 1
    assert count(migrated_db.engine, "work_schedules") == 3
    assert count(migrated_db.engine, "positions") == 14
    assert count(migrated_db.engine, "employees") == 13
    assert count(migrated_db.engine, "employment_contracts") == 13
    assert count(migrated_db.engine, "leave_balances") == 15
    assert count(migrated_db.engine, "coverage_requirements") == 4
    assert count(migrated_db.engine, "blackout_periods") == 2
    assert count(migrated_db.engine, "approval_policies") == 1
    assert count(migrated_db.engine, "requests") == 11
    assert count(migrated_db.engine, "approvals") == 4
    assert count(migrated_db.engine, "document_templates") == 1
    assert count(migrated_db.engine, "documents") == 1
    assert count(migrated_db.engine, "absences") == 5
    assert count(migrated_db.engine, "requisitions") == 1
    assert count(migrated_db.engine, "candidates") == 3
    assert count(migrated_db.engine, "interviews") == 1
    assert count(migrated_db.engine, "scorecards") == 2
    assert count(migrated_db.engine, "notice_rules") == 5
    assert count(migrated_db.engine, "compensation_rules") == 2
    assert count(migrated_db.engine, "offboarding_cases") == 1
    assert count(migrated_db.engine, "lifecycle_tasks") == 6
    with migrated_db.engine.connect() as connection:
        extra_candidate = connection.execute(
            text("SELECT count(*) FROM candidates WHERE email = 'extra@example.invalid'")
        ).scalar_one()
    assert extra_candidate == 0
    with migrated_db.engine.connect() as connection:
        restored = connection.execute(
            text("SELECT is_active FROM work_schedules WHERE code = 'SCH-STD-5-2'")
        ).scalar_one()
    assert restored is True


def test_reference_fallback_and_completeness(migrated_db: MigratedDb) -> None:
    seed_all(migrated_db.engine)
    with Session(migrated_db.engine) as session:
        repository = SqlReferenceRepository(session)
        labels = repository.labels()
        locales = repository.locales()

    assert locales.chain("ru") == ("ru", "en")
    assert labels.label("role", "manager", "ru") == "Руководитель"
    assert labels.label("role", "hr", "ru") == "HR-специалист"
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


def test_seed_reconciles_previous_migration_rows(migrated_db: MigratedDb) -> None:
    """A 0001 -> 0002 upgrade creates random ids; the seed resolves natural keys."""
    from uuid import uuid4

    existing_org = uuid4()
    existing_person = uuid4()
    existing_unit = uuid4()
    existing_user = uuid4()
    existing_role = uuid4()
    existing_identity = uuid4()
    with migrated_db.engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO organizations (id, code, name, legal_name, country_code) "
                "VALUES (:id, 'STAFFLOOP-DEMO', 'Demo', 'Demo SRL', 'MD')"
            ),
            {"id": existing_org},
        )
        connection.execute(
            text(
                "INSERT INTO org_units "
                "(id, organization_id, code, name, unit_type, path) "
                "VALUES (:id, :org, 'DOCS', 'Document Services', 'department', :path)"
            ),
            {"id": existing_unit, "org": existing_org, "path": f"/{existing_unit}/"},
        )
        connection.execute(
            text(
                "INSERT INTO people (id, organization_id, first_name, last_name, locale, email) "
                "VALUES (:id, :org, 'Andrei', 'Rusu', 'ru', 'andrei.rusu@example.invalid')"
            ),
            {"id": existing_person, "org": existing_org},
        )
        connection.execute(
            text(
                "INSERT INTO users (id, organization_id, person_id, status) "
                "VALUES (:id, :org, :person, 'active')"
            ),
            {"id": existing_user, "org": existing_org, "person": existing_person},
        )
        connection.execute(
            text(
                "INSERT INTO auth_identities "
                "(id, organization_id, user_id, provider, issuer, subject, email_at_provider, "
                "email_verified) "
                "VALUES (:id, :org, :user, 'local', 'staffloop', :subject, "
                "'andrei.rusu@example.invalid', true)"
            ),
            {
                "id": existing_identity,
                "org": existing_org,
                "user": existing_user,
                "subject": str(existing_user),
            },
        )
        connection.execute(
            text(
                "INSERT INTO roles (id, organization_id, code, scope_kind, rank, is_system) "
                "VALUES (:id, :org, 'director', 'company', 30, true)"
            ),
            {"id": existing_role, "org": existing_org},
        )
        connection.execute(
            text(
                "INSERT INTO user_role_assignments "
                "(id, user_id, role_id, scope_type, valid_from) "
                "VALUES (:id, :user, :role, 'company', :from_date)"
            ),
            {
                "id": uuid4(),
                "user": existing_user,
                "role": existing_role,
                "from_date": datetime(2025, 12, 1, tzinfo=UTC),
            },
        )

    seed_all(migrated_db.engine)

    with migrated_db.engine.connect() as connection:
        resolved_org = connection.execute(
            text("SELECT id FROM organizations WHERE code = 'STAFFLOOP-DEMO'")
        ).scalar_one()
        resolved_person = connection.execute(
            text("SELECT id FROM people WHERE email = 'andrei.rusu@example.invalid'")
        ).scalar_one()
        resolved_user = connection.execute(
            text("SELECT id FROM users WHERE person_id = :person"), {"person": existing_person}
        ).scalar_one()
        resolved_role = connection.execute(
            text("SELECT id FROM roles WHERE code = 'director'")
        ).scalar_one()
        resolved_unit = connection.execute(
            text("SELECT id FROM org_units WHERE code = 'DOCS'")
        ).scalar_one()
        manager_scope = connection.execute(
            text("SELECT scope_id FROM user_role_assignments WHERE user_id = :user"),
            {"user": user_id(4)},
        ).scalar_one()
        assignment_role = connection.execute(
            text("SELECT role_id FROM user_role_assignments WHERE user_id = :user"),
            {"user": existing_user},
        ).scalar_one()
        identity_id = connection.execute(
            text(
                "SELECT id FROM auth_identities WHERE user_id = :user "
                "AND provider = 'local' AND issuer = 'staffloop'"
            ),
            {"user": existing_user},
        ).scalar_one()
        demo_org = connection.execute(text("SELECT organization_id FROM demo_state")).scalar_one()

    assert resolved_org == existing_org
    assert resolved_person == existing_person
    assert resolved_user == existing_user
    assert resolved_role == existing_role
    assert resolved_unit == existing_unit
    assert manager_scope == existing_unit
    assert assignment_role == existing_role
    assert identity_id == existing_identity
    assert demo_org == existing_org
    assert count(migrated_db.engine, "users") == 14
    assert count(migrated_db.engine, "user_role_assignments") == 14


def test_absence_type_seed_metadata_matches_presets(migrated_db: MigratedDb) -> None:
    seed_all(migrated_db.engine)
    spec = yaml.safe_load((Path(__file__).resolve().parents[2] / "SPEC/06_SEED.yaml").read_text())
    rows = {row["code"]: row for row in spec["seed"]["absence_types"]}
    assert set(rows) == {code.value for code in AbsenceCode}
    for code, absence_type in ABSENCE_TYPES.items():
        row = rows[code.value]
        assert row["verify"] is absence_type.verify
        assert row["pending_reform"] is absence_type.pending_reform
        assert row["document_gate"] is absence_type.document_gate


def test_seeded_absence_rows_match_spec_06(migrated_db: MigratedDb) -> None:
    seed_all(migrated_db.engine)
    spec = yaml.safe_load((Path(__file__).resolve().parents[2] / "SPEC/06_SEED.yaml").read_text())
    spec_types = {row["code"]: row for row in spec["seed"]["absence_types"]}
    spec_rules = {row["code"]: row for row in spec["seed"]["accrual_rules"]}
    spec_delegation = spec["seed"]["delegation_rules"][0]

    with migrated_db.engine.connect() as connection:
        type_rows = connection.execute(text("SELECT * FROM absence_types")).mappings().all()
        rule_rows = connection.execute(text("SELECT * FROM accrual_rules")).mappings().all()
        delegation = connection.execute(text("SELECT * FROM delegation_rules")).mappings().one()

    assert len(type_rows) == 7
    for row in type_rows:
        expected = spec_types[row["code"]]
        assert str(row["id"]) == expected["id"]
        assert str(row["organization_id"]) == expected["organization_id"]
        for field in (
            "unit",
            "requires_approval",
            "requires_documents",
            "document_kind",
            "document_gate",
            "coverage_alert",
            "paid",
            "statutory",
            "policy_only",
            "max_days_per_year",
            "max_days_per_request",
            "min_split_part_days",
            "payment_config",
            "variants",
            "legal_basis",
            "source_ref",
            "verify",
            "pending_reform",
            "is_active",
        ):
            actual = row[field]
            wanted = expected.get(field)
            if field in {"max_days_per_year", "max_days_per_request", "min_split_part_days"}:
                assert actual == (Decimal(str(wanted)) if wanted is not None else None), (
                    row["code"],
                    field,
                )
            else:
                assert actual == wanted, (row["code"], field)

    assert len(rule_rows) == 3
    for row in rule_rows:
        expected = spec_rules[row["code"]]
        assert str(row["id"]) == expected["id"]
        assert str(row["absence_type_id"]) == expected["absence_type_id"]
        assert row["method"] == expected["method"]
        assert row["days_per_year"] == Decimal(str(expected["days_per_year"]))
        assert row["waiting_period_months"] == expected["waiting_period_months"]
        assert row["prorate_by_fte"] is expected["prorate_by_fte"]
        assert row["effective_from"].isoformat() == expected["effective_from"]
        assert row["legal_basis"] == expected["legal_basis"]
        assert row["source_ref"] == expected["source_ref"]
        assert row["verify"] is expected["verify"]
        assert row["pending_reform"] is expected["pending_reform"]
        assert row["is_active"] is expected["is_active"]

    assert str(delegation["id"]) == spec_delegation["id"]
    assert str(delegation["organization_id"]) == spec_delegation["organization_id"]
    assert str(delegation["delegator_user_id"]) == spec_delegation["delegator_user_id"]
    assert str(delegation["delegate_user_id"]) == spec_delegation["delegate_user_id"]
    assert str(delegation["created_by_user_id"]) == spec_delegation["created_by_user_id"]
    assert delegation["scope"] == spec_delegation["scope"]
    assert delegation["reason_code"] == spec_delegation["reason_code"]
    assert delegation["reason"] == spec_delegation["reason"]
    assert delegation["starts_at"] == datetime.fromisoformat(spec_delegation["starts_at"])
    assert delegation["ends_at"] == datetime.fromisoformat(spec_delegation["ends_at"])
    assert delegation["is_active"] is spec_delegation["is_active"]
    assert delegation["revoked_at"] is None


def test_seed_reuses_existing_absence_ids(migrated_db: MigratedDb) -> None:
    existing_type = uuid4()
    existing_rule = uuid4()
    with migrated_db.engine.begin() as connection:
        connection.execute(
            insert(organizations).values(
                id=ORG_ID,
                code="STAFFLOOP-DEMO",
                name="Demo",
                legal_name="Demo SRL",
                country_code="MD",
            )
        )
        type_row = absence_type_rows(ORG_ID)[0]
        type_row["id"] = existing_type
        connection.execute(insert(absence_types).values(**type_row))
        rule_row = accrual_rule_rows(ORG_ID)[0]
        rule_row["id"] = existing_rule
        rule_row["absence_type_id"] = existing_type
        connection.execute(insert(accrual_rules).values(**rule_row))

    seed_all(migrated_db.engine)

    with migrated_db.engine.connect() as connection:
        type_id = connection.execute(
            text("SELECT id FROM absence_types WHERE code = 'annual'")
        ).scalar_one()
        rule = connection.execute(
            text("SELECT id, absence_type_id FROM accrual_rules WHERE code = 'AR-ANNUAL-2026'")
        ).one()
    assert type_id == existing_type
    assert rule.id == existing_rule
    assert rule.absence_type_id == existing_type
    assert count(migrated_db.engine, "absence_types") == 7
    assert count(migrated_db.engine, "accrual_rules") == 3


SPEC_COLUMNS: dict[str, tuple[str, ...]] = {
    "work_schedules": (
        "id",
        "organization_id",
        "code",
        "name",
        "kind",
        "timezone",
        "weekly_hours",
        "workdays",
        "daily_hours",
        "break_minutes",
        "fte",
        "rotation_cycle_days",
        "rotation_on_days",
        "rotation_anchor_date",
        "is_active",
        "effective_from",
        "effective_to",
        "created_at",
        "updated_at",
        "version",
    ),
    "positions": (
        "id",
        "organization_id",
        "org_unit_id",
        "code",
        "title",
        "role_family",
        "fte",
        "is_manager",
        "default_schedule_id",
        "is_active",
        "created_at",
        "updated_at",
        "version",
    ),
    "employees": (
        "id",
        "organization_id",
        "person_id",
        "employee_no",
        "org_unit_id",
        "position_id",
        "manager_employee_id",
        "status",
        "hire_date",
        "probation_start_date",
        "probation_end_date",
        "termination_date",
        "termination_reason",
        "fte",
        "schedule_id",
        "created_at",
        "updated_at",
        "version",
    ),
    "employment_contracts": (
        "id",
        "organization_id",
        "employee_id",
        "contract_no",
        "contract_type",
        "term_type",
        "start_date",
        "end_date",
        "probation_applies",
        "probation_months",
        "probation_end_date",
        "weekly_hours",
        "fte",
        "gross_salary",
        "currency",
        "signed_at",
        "effective_from",
        "effective_to",
        "terminated_at",
        "termination_reason",
        "is_current",
        "created_at",
        "updated_at",
        "version",
    ),
    "leave_balances": (
        "id",
        "organization_id",
        "employee_id",
        "absence_type_id",
        "period_year",
        "unit",
        "entitlement_days",
        "carried_over_days",
        "used_days",
        "pending_days",
        "adjustment_days",
        "expires_at",
        "created_at",
        "updated_at",
        "version",
    ),
    "coverage_requirements": (
        "id",
        "organization_id",
        "org_unit_id",
        "code",
        "name",
        "scope",
        "applies_to_role",
        "minimum_staff",
        "minimum_fte",
        "max_concurrent_absence",
        "severity",
        "is_active",
        "effective_from",
        "effective_to",
        "created_at",
        "updated_at",
        "version",
    ),
    "blackout_periods": (
        "id",
        "organization_id",
        "org_unit_id",
        "code",
        "name",
        "starts_on",
        "ends_on",
        "reason",
        "affects_absence_types",
        "blocks_auto_approval",
        "allows_exceptions",
        "created_by_user_id",
        "created_at",
        "updated_at",
        "version",
    ),
    "approval_policies": (
        "id",
        "organization_id",
        "code",
        "name",
        "domain",
        "version_no",
        "effective_from",
        "effective_to",
        "published_at",
        "superseded_at",
        "legal_basis",
        "source_ref",
        "verify",
        "pending_reform",
        "description",
        "created_at",
        "updated_at",
        "version",
    ),
    "requests": (
        "id",
        "organization_id",
        "request_no",
        "request_type",
        "absence_type_id",
        "subject_employee_id",
        "requested_by_user_id",
        "created_by_user_id",
        "org_unit_id",
        "starts_on",
        "ends_on",
        "unit",
        "days_count",
        "hours_count",
        "status",
        "policy_id",
        "policy_version",
        "current_approver_user_id",
        "submitted_at",
        "decided_at",
        "materialized_at",
        "closed_at",
        "cancelled_at",
        "vetoed_at",
        "veto_until",
        "reason",
        "decision_note",
        "created_at",
        "updated_at",
        "version",
    ),
    "approvals": (
        "id",
        "request_id",
        "step_no",
        "approver_user_id",
        "delegated_from_user_id",
        "is_fallback",
        "status",
        "decided_at",
        "comment",
        "created_at",
        "updated_at",
        "version",
    ),
    "absences": (
        "id",
        "organization_id",
        "employee_id",
        "absence_type_id",
        "request_id",
        "status",
        "starts_on",
        "ends_on",
        "unit",
        "days_count",
        "working_days_count",
        "hours_count",
        "document_id",
        "pay_split",
        "coverage_snapshot",
        "coverage_alert",
        "recorded_by_user_id",
        "recorded_at",
        "created_at",
        "updated_at",
        "version",
    ),
    "document_templates": (
        "id",
        "organization_id",
        "family",
        "locale",
        "template_version",
        "storage_key",
        "file_name",
        "sha256",
        "fields",
        "is_active",
        "published_at",
        "retired_at",
        "created_at",
        "updated_at",
        "version",
    ),
    "documents": (
        "id",
        "organization_id",
        "family",
        "order_type",
        "locale",
        "template_id",
        "template_version",
        "template_sha256",
        "status",
        "doc_number",
        "issued_on",
        "employee_id",
        "candidate_id",
        "offer_id",
        "request_id",
        "offboarding_case_id",
        "file_name",
        "storage_key",
        "mime_type",
        "size_bytes",
        "sha256",
        "generated_at",
        "voided_at",
        "voided_reason",
        "created_at",
        "updated_at",
        "version",
    ),
    "people": (
        "id",
        "organization_id",
        "first_name",
        "last_name",
        "middle_name",
        "birth_date",
        "email",
        "phone",
        "national_id",
        "address",
        "locale",
        "created_at",
        "updated_at",
        "version",
    ),
    "requisitions": (
        "id",
        "organization_id",
        "org_unit_id",
        "position_id",
        "code",
        "title",
        "headcount",
        "term_type",
        "fte",
        "salary_min",
        "salary_max",
        "currency",
        "reason",
        "hiring_manager_employee_id",
        "requested_by_user_id",
        "approved_by_user_id",
        "opened_at",
        "closed_at",
        "filled_at",
        "created_at",
        "updated_at",
        "version",
    ),
    "candidates": (
        "id",
        "organization_id",
        "requisition_id",
        "person_id",
        "first_name",
        "last_name",
        "email",
        "phone",
        "source",
        "status",
        "cv_document_id",
        "cv_parsed",
        "applied_at",
        "rejected_at",
        "rejection_reason",
        "created_at",
        "updated_at",
        "version",
    ),
    "interviews": (
        "id",
        "organization_id",
        "candidate_id",
        "requisition_id",
        "round",
        "scheduled_at",
        "duration_minutes",
        "mode",
        "interviewer_employee_ids",
        "proposed_slots",
        "completed_at",
        "cancelled_at",
        "created_at",
        "updated_at",
        "version",
    ),
    "scorecards": (
        "id",
        "organization_id",
        "interview_id",
        "interviewer_user_id",
        "interviewer_employee_id",
        "is_blind",
        "recommendation",
        "ratings",
        "strengths",
        "concerns",
        "summary",
        "content_hash",
        "submitted_at",
        "created_at",
        "updated_at",
        "version",
    ),
    "notice_rules": (
        "id",
        "organization_id",
        "code",
        "effect",
        "position_kind",
        "notice_days",
        "notice_unit",
        "withdrawal_days",
        "legal_basis",
        "source_ref",
        "verify",
        "effective_from",
        "effective_to",
        "is_active",
        "created_at",
        "updated_at",
        "version",
    ),
    "compensation_rules": (
        "id",
        "organization_id",
        "code",
        "method",
        "absence_type_id",
        "rate_basis",
        "multiplier",
        "includes_allowances",
        "legal_basis",
        "source_ref",
        "verify",
        "effective_from",
        "effective_to",
        "is_active",
        "created_at",
        "updated_at",
        "version",
    ),
    "offboarding_cases": (
        "id",
        "organization_id",
        "employee_id",
        "case_no",
        "status",
        "reason",
        "initiated_at",
        "notice_start_date",
        "last_working_day",
        "termination_date",
        "notice_days",
        "notice_basis",
        "resignation_received_on",
        "withdrawal_deadline",
        "withdrawal_received_on",
        "unused_leave_days",
        "compensation_amount",
        "currency",
        "settled_at",
        "terminated_at",
        "archived_at",
        "cancelled_at",
        "initiated_by_user_id",
        "approved_by_user_id",
        "created_at",
        "updated_at",
        "version",
    ),
    "lifecycle_tasks": (
        "id",
        "organization_id",
        "employee_id",
        "offboarding_case_id",
        "task_type",
        "title",
        "description",
        "assigned_user_id",
        "status",
        "due_at",
        "completed_at",
        "completed_by_user_id",
        "sequence",
        "blocked_reason",
        "created_at",
        "updated_at",
        "version",
    ),
}


def _assert_seed_value(actual: object, expected: object) -> None:
    """Compare a SQLAlchemy value with its YAML literal."""
    from datetime import date as date_type
    from datetime import datetime as datetime_type
    from decimal import Decimal as DecimalType
    from uuid import UUID as UUIDType

    if actual is None:
        assert expected is None
        return
    if isinstance(actual, datetime_type):
        assert actual == datetime_type.fromisoformat(str(expected)).astimezone(UTC)
        return
    if isinstance(actual, date_type):
        assert actual == date_type.fromisoformat(str(expected))
        return
    if isinstance(actual, DecimalType):
        assert actual == DecimalType(str(expected))
        return
    if isinstance(actual, UUIDType):
        assert str(actual) == expected
        return
    if isinstance(actual, list):
        assert isinstance(expected, list)
        assert len(actual) == len(expected)
        for actual_item, expected_item in zip(actual, expected, strict=True):
            _assert_seed_value(actual_item, expected_item)
        return
    assert actual == expected


def _assert_rows_match_spec(
    actual_rows: list[dict[str, object]],
    spec_rows: list[dict[str, object]],
    key: str,
    columns: tuple[str, ...],
) -> None:
    actual = {str(row[key]): row for row in actual_rows}
    expected = {str(row[key]): row for row in spec_rows}
    assert set(actual) == set(expected)
    for identifier, spec_row in expected.items():
        row = actual[identifier]
        for field in columns:
            assert field in row, (identifier, field)
            _assert_seed_value(row[field], spec_row.get(field))


def test_seed_loads_schedules_and_positions(migrated_db: MigratedDb) -> None:
    report = seed_all(migrated_db.engine)

    assert report.work_schedules == 3
    assert report.positions == 14
    assert count(migrated_db.engine, "work_schedules") == 3
    assert count(migrated_db.engine, "positions") == 14
    assert count(migrated_db.engine, "employees") == 13
    assert count(migrated_db.engine, "employment_contracts") == 13
    assert count(migrated_db.engine, "leave_balances") == 15
    assert count(migrated_db.engine, "coverage_requirements") == 4
    assert count(migrated_db.engine, "blackout_periods") == 2

    with migrated_db.engine.connect() as connection:
        schedules = (
            connection.execute(
                text(
                    "SELECT code, kind, fte, workdays, rotation_cycle_days "
                    "FROM work_schedules ORDER BY code"
                )
            )
            .mappings()
            .all()
        )
        positions = (
            connection.execute(
                text(
                    "SELECT p.code, p.fte, p.is_manager, s.code AS schedule_code, u.code AS unit_code "
                    "FROM positions p "
                    "JOIN work_schedules s ON s.id = p.default_schedule_id "
                    "JOIN org_units u ON u.id = p.org_unit_id "
                    "ORDER BY p.code"
                )
            )
            .mappings()
            .all()
        )

    schedules_by_code = {row.code: row for row in schedules}
    assert set(schedules_by_code) == {"SCH-STD-5-2", "SCH-ROT-2-2", "SCH-PT-0-5"}
    assert schedules_by_code["SCH-ROT-2-2"].kind == "rotation_2_2"
    assert schedules_by_code["SCH-STD-5-2"].kind == "weekly"
    assert schedules_by_code["SCH-PT-0-5"].kind == "hourly"
    assert schedules_by_code["SCH-ROT-2-2"].rotation_cycle_days == 4
    assert schedules_by_code["SCH-STD-5-2"].workdays == [1, 2, 3, 4, 5]
    assert schedules_by_code["SCH-PT-0-5"].fte == Decimal("0.50")

    positions_by_code = {row.code: row for row in positions}
    assert len(positions_by_code) == 14
    assert positions_by_code["POS-001"].is_manager is True
    assert positions_by_code["POS-003"].fte == Decimal("0.50")
    assert positions_by_code["POS-003"].schedule_code == "SCH-PT-0-5"
    assert positions_by_code["POS-007"].schedule_code == "SCH-ROT-2-2"
    assert positions_by_code["POS-013"].unit_code == "FIN"
    assert positions_by_code["POS-014"].unit_code == "TECH"
    assert positions_by_code["POS-014"].is_manager is False


def test_schedules_and_positions_match_spec_06(migrated_db: MigratedDb) -> None:
    seed_all(migrated_db.engine)
    spec = yaml.safe_load((Path(__file__).resolve().parents[2] / "SPEC/06_SEED.yaml").read_text())
    spec_seed = spec["seed"]

    with migrated_db.engine.connect() as connection:
        actual = {
            "work_schedules": connection.execute(text("SELECT * FROM work_schedules"))
            .mappings()
            .all(),
            "positions": connection.execute(text("SELECT * FROM positions")).mappings().all(),
        }

    assert len(actual["work_schedules"]) == 3
    assert len(actual["positions"]) == 14
    for table, key in (("work_schedules", "id"), ("positions", "id")):
        _assert_rows_match_spec(
            [dict(row) for row in actual[table]],
            spec_seed[table],
            key,
            SPEC_COLUMNS[table],
        )
    schedules = {str(row["code"]): row for row in actual["work_schedules"]}
    assert schedules["SCH-STD-5-2"]["rotation_cycle_days"] is None
    assert schedules["SCH-STD-5-2"]["rotation_on_days"] is None
    assert schedules["SCH-STD-5-2"]["rotation_anchor_date"] is None
    assert schedules["SCH-PT-0-5"]["rotation_cycle_days"] is None
    assert schedules["SCH-PT-0-5"]["rotation_on_days"] is None
    assert schedules["SCH-PT-0-5"]["rotation_anchor_date"] is None


def test_seed_reuses_existing_schedule_and_position_ids(migrated_db: MigratedDb) -> None:
    existing_schedule = uuid4()
    existing_part_time = uuid4()
    existing_position = uuid4()
    with migrated_db.engine.begin() as connection:
        connection.execute(
            insert(organizations).values(
                id=ORG_ID,
                code="STAFFLOOP-DEMO",
                name="Demo",
                legal_name="Demo SRL",
                country_code="MD",
            )
        )
        connection.execute(
            insert(org_units).values(
                id=MGMT_UNIT_ID,
                organization_id=ORG_ID,
                code="MGMT",
                name="Management",
                unit_type="company",
                path=f"/{MGMT_UNIT_ID}/",
                is_active=True,
            )
        )
        connection.execute(
            insert(work_schedules).values(
                id=existing_schedule,
                organization_id=ORG_ID,
                code="SCH-STD-5-2",
                name="Existing schedule",
                kind="weekly",
                timezone="Europe/Chisinau",
                weekly_hours=40,
                workdays=[1, 2, 3, 4, 5],
                daily_hours=8,
                break_minutes=60,
                fte=1,
                is_active=True,
                effective_from=date(2026, 1, 1),
            )
        )
        connection.execute(
            insert(work_schedules).values(
                id=existing_part_time,
                organization_id=ORG_ID,
                code="SCH-PT-0-5",
                name="Existing part time",
                kind="hourly",
                timezone="Europe/Chisinau",
                weekly_hours=20,
                workdays=[1, 2, 3, 4, 5],
                daily_hours=4,
                break_minutes=30,
                fte=0.5,
                is_active=True,
                effective_from=date(2026, 1, 1),
            )
        )
        connection.execute(
            insert(positions).values(
                id=existing_position,
                organization_id=ORG_ID,
                org_unit_id=MGMT_UNIT_ID,
                code="POS-001",
                title="Existing position",
                role_family="leadership",
                fte=1,
                is_manager=True,
                default_schedule_id=existing_part_time,
                is_active=True,
            )
        )

    seed_all(migrated_db.engine)

    with migrated_db.engine.connect() as connection:
        schedule_id = connection.execute(
            text("SELECT id FROM work_schedules WHERE code = 'SCH-STD-5-2'")
        ).scalar_one()
        position = connection.execute(
            text("SELECT id, default_schedule_id FROM positions WHERE code = 'POS-001'")
        ).one()
    assert schedule_id == existing_schedule
    assert position.id == existing_position
    assert position.default_schedule_id == existing_schedule
    assert count(migrated_db.engine, "work_schedules") == 3
    assert count(migrated_db.engine, "positions") == 14


def test_seed_loads_employees_and_contracts(migrated_db: MigratedDb) -> None:
    report = seed_all(migrated_db.engine)

    assert report.employees == 13
    assert report.employment_contracts == 13
    assert count(migrated_db.engine, "employees") == 13
    assert count(migrated_db.engine, "employment_contracts") == 13
    assert count(migrated_db.engine, "leave_balances") == 15
    assert count(migrated_db.engine, "coverage_requirements") == 4
    assert count(migrated_db.engine, "blackout_periods") == 2

    with migrated_db.engine.connect() as connection:
        employee = (
            connection.execute(
                text(
                    "SELECT status, termination_date, termination_reason, current_contract_id "
                    "FROM employees WHERE employee_no = 'EMP-0009'"
                )
            )
            .mappings()
            .one()
        )
        managers = (
            connection.execute(
                text("SELECT code, manager_employee_id FROM org_units ORDER BY code")
            )
            .mappings()
            .all()
        )
        contracts = (
            connection.execute(
                text(
                    "SELECT contract_no, term_type, is_current, probation_end_date "
                    "FROM employment_contracts ORDER BY contract_no"
                )
            )
            .mappings()
            .all()
        )
        pointers = connection.execute(
            text(
                "SELECT count(*) FROM employees "
                "WHERE current_contract_id IS NULL OR current_contract_id NOT IN "
                "(SELECT id FROM employment_contracts)"
            )
        ).scalar_one()

    assert employee.status == "leaving"
    assert employee.termination_date.isoformat() == "2026-06-22"
    assert employee.termination_reason == "resignation"
    assert employee.current_contract_id is not None
    assert {
        row.code: str(row.manager_employee_id) if row.manager_employee_id else None
        for row in managers
    } == {
        "DOCS": "06000000-0000-4000-8000-000000000004",
        "FIN": "06000000-0000-4000-8000-000000000011",
        "HRADM": "06000000-0000-4000-8000-000000000002",
        "MGMT": "06000000-0000-4000-8000-000000000001",
        "TECH": None,
    }
    assert len(contracts) == 13
    assert all(row.is_current for row in contracts)
    fixed_term = next(row for row in contracts if row.contract_no == "CIM-2023-001")
    assert fixed_term.term_type == "fixed_term"
    assert fixed_term.probation_end_date.isoformat() == "2023-05-15"
    assert pointers == 0


def test_employees_and_contracts_match_spec_06(migrated_db: MigratedDb) -> None:
    seed_all(migrated_db.engine)
    spec = yaml.safe_load((Path(__file__).resolve().parents[2] / "SPEC/06_SEED.yaml").read_text())
    spec_seed = spec["seed"]

    with migrated_db.engine.connect() as connection:
        actual = {
            "employees": connection.execute(text("SELECT * FROM employees")).mappings().all(),
            "employment_contracts": connection.execute(text("SELECT * FROM employment_contracts"))
            .mappings()
            .all(),
        }

    assert len(actual["employees"]) == 13
    assert len(actual["employment_contracts"]) == 13
    for table, key in (("employees", "id"), ("employment_contracts", "id")):
        _assert_rows_match_spec(
            [dict(row) for row in actual[table]],
            spec_seed[table],
            key,
            SPEC_COLUMNS[table],
        )


def test_deferred_current_contract_pointers_match_spec(migrated_db: MigratedDb) -> None:
    seed_all(migrated_db.engine)
    spec = yaml.safe_load((Path(__file__).resolve().parents[2] / "SPEC/06_SEED.yaml").read_text())
    expected = {
        row["match"]["id"]: row["set"]["current_contract_id"]
        for row in spec["meta"]["deferred_updates"]
        if row["table"] == "employees"
    }
    with migrated_db.engine.connect() as connection:
        actual = {
            str(row.id): str(row.current_contract_id)
            for row in connection.execute(
                text("SELECT id, current_contract_id FROM employees")
            ).all()
        }
    assert len(expected) == 13
    assert actual == expected


def test_seed_reuses_existing_employee_and_contract_ids(migrated_db: MigratedDb) -> None:
    existing_employee = uuid4()
    existing_contract = uuid4()
    existing_schedule = uuid4()
    with migrated_db.engine.begin() as connection:
        connection.execute(
            insert(organizations).values(
                id=ORG_ID,
                code="STAFFLOOP-DEMO",
                name="Demo",
                legal_name="Demo SRL",
                country_code="MD",
            )
        )
        connection.execute(
            insert(org_units).values(
                id=MGMT_UNIT_ID,
                organization_id=ORG_ID,
                code="MGMT",
                name="Management",
                unit_type="company",
                path=f"/{MGMT_UNIT_ID}/",
                is_active=True,
            )
        )
        connection.execute(
            insert(people).values(
                id=person_id(1),
                organization_id=ORG_ID,
                first_name="Andrei",
                last_name="Rusu",
                locale="ru",
                email="andrei.rusu@example.invalid",
            )
        )
        connection.execute(
            insert(work_schedules).values(
                id=existing_schedule,
                organization_id=ORG_ID,
                code="SCH-STD-5-2",
                name="Existing schedule",
                kind="weekly",
                timezone="Europe/Chisinau",
                weekly_hours=40,
                workdays=[1, 2, 3, 4, 5],
                daily_hours=8,
                break_minutes=60,
                fte=1,
                is_active=True,
                effective_from=date(2026, 1, 1),
            )
        )
        connection.execute(
            insert(positions).values(
                id=uuid4(),
                organization_id=ORG_ID,
                org_unit_id=MGMT_UNIT_ID,
                code="POS-001",
                title="Existing position",
                role_family="leadership",
                fte=1,
                is_manager=True,
                is_active=True,
            )
        )
        connection.execute(
            insert(employees).values(
                id=existing_employee,
                organization_id=ORG_ID,
                person_id=person_id(1),
                employee_no="EMP-0001",
                org_unit_id=MGMT_UNIT_ID,
                status="active",
                hire_date=date(2019, 2, 1),
                fte=1,
                schedule_id=existing_schedule,
            )
        )
        connection.execute(
            insert(employment_contracts).values(
                id=existing_contract,
                organization_id=ORG_ID,
                employee_id=existing_employee,
                contract_no="CIM-2019-001",
                contract_type="cim",
                term_type="indefinite",
                start_date=date(2019, 2, 1),
                probation_applies=True,
                weekly_hours=40,
                fte=1,
                gross_salary=45000,
                currency="MDL",
                effective_from=date(2019, 2, 1),
                is_current=True,
            )
        )

    seed_all(migrated_db.engine)

    with migrated_db.engine.connect() as connection:
        employee = connection.execute(
            text("SELECT id, current_contract_id FROM employees WHERE employee_no = 'EMP-0001'")
        ).one()
        contract = connection.execute(
            text(
                "SELECT id, employee_id FROM employment_contracts WHERE contract_no = 'CIM-2019-001'"
            )
        ).one()
    assert employee.id == existing_employee
    assert employee.current_contract_id == existing_contract
    assert contract.id == existing_contract
    assert contract.employee_id == existing_employee
    assert count(migrated_db.engine, "employees") == 13
    assert count(migrated_db.engine, "employment_contracts") == 13


def test_seed_loads_leave_balances_and_availability_config(migrated_db: MigratedDb) -> None:
    report = seed_all(migrated_db.engine)

    assert report.leave_balances == 15
    assert report.coverage_requirements == 4
    assert report.blackout_periods == 2
    assert count(migrated_db.engine, "leave_balances") == 15
    assert count(migrated_db.engine, "coverage_requirements") == 4
    assert count(migrated_db.engine, "blackout_periods") == 2

    with migrated_db.engine.connect() as connection:
        maternity = (
            connection.execute(
                text(
                    "SELECT b.entitlement_days, b.used_days FROM leave_balances b "
                    "JOIN employees e ON e.id = b.employee_id "
                    "JOIN absence_types t ON t.id = b.absence_type_id "
                    "WHERE e.employee_no = 'EMP-0002' AND t.code = 'maternity'"
                )
            )
            .mappings()
            .one()
        )
        pending = (
            connection.execute(
                text(
                    "SELECT b.used_days, b.pending_days FROM leave_balances b "
                    "JOIN employees e ON e.id = b.employee_id "
                    "JOIN absence_types t ON t.id = b.absence_type_id "
                    "WHERE e.employee_no = 'EMP-0003' AND t.code = 'annual'"
                )
            )
            .mappings()
            .one()
        )
        coverage = (
            connection.execute(
                text(
                    "SELECT c.code, c.scope, c.applies_to_role, c.minimum_staff, c.severity, u.code AS unit "
                    "FROM coverage_requirements c JOIN org_units u ON u.id = c.org_unit_id "
                    "ORDER BY c.code"
                )
            )
            .mappings()
            .all()
        )
        blackouts = (
            connection.execute(
                text(
                    "SELECT code, org_unit_id, affects_absence_types, created_by_user_id "
                    "FROM blackout_periods ORDER BY code"
                )
            )
            .mappings()
            .all()
        )

    assert maternity.entitlement_days == Decimal("126.00")
    assert maternity.used_days == Decimal("126.00")
    assert pending.used_days == Decimal("2.00")
    assert pending.pending_days == Decimal("12.00")
    assert [row.code for row in coverage] == [
        "COV-DOCS-COORD",
        "COV-DOCS-SPEC",
        "COV-FIN",
        "COV-HRADM",
    ]
    assert coverage[1].minimum_staff == 2
    assert coverage[1].severity == "hard"
    assert coverage[3].scope == "org_unit"
    assert coverage[3].severity == "soft"
    blackouts_by_code = {row.code: row for row in blackouts}
    assert blackouts_by_code["BO-2026-YEAREND"].org_unit_id is None
    assert blackouts_by_code["BO-2026-YEAREND"].affects_absence_types == [
        "annual",
        "time_off",
    ]
    assert str(blackouts_by_code["BO-2026-YEAREND"].created_by_user_id) == (
        "05000000-0000-4000-8000-000000000001"
    )
    assert blackouts_by_code["BO-2026-AUDITPEAK"].affects_absence_types == ["annual"]


def test_leave_balances_and_availability_match_spec_06(migrated_db: MigratedDb) -> None:
    seed_all(migrated_db.engine)
    spec = yaml.safe_load((Path(__file__).resolve().parents[2] / "SPEC/06_SEED.yaml").read_text())
    spec_seed = spec["seed"]

    with migrated_db.engine.connect() as connection:
        actual = {
            "leave_balances": connection.execute(text("SELECT * FROM leave_balances"))
            .mappings()
            .all(),
            "coverage_requirements": connection.execute(text("SELECT * FROM coverage_requirements"))
            .mappings()
            .all(),
            "blackout_periods": connection.execute(text("SELECT * FROM blackout_periods"))
            .mappings()
            .all(),
        }

    assert len(actual["leave_balances"]) == 15
    assert len(actual["coverage_requirements"]) == 4
    assert len(actual["blackout_periods"]) == 2
    for table, key in (
        ("leave_balances", "id"),
        ("coverage_requirements", "id"),
        ("blackout_periods", "id"),
    ):
        _assert_rows_match_spec(
            [dict(row) for row in actual[table]],
            spec_seed[table],
            key,
            SPEC_COLUMNS[table],
        )


def test_seed_loads_requests_and_approvals(migrated_db: MigratedDb) -> None:
    report = seed_all(migrated_db.engine)

    assert report.approval_policies == 1
    assert report.requests == 11
    assert report.approvals == 4
    assert count(migrated_db.engine, "approval_policies") == 1
    assert count(migrated_db.engine, "requests") == 11
    assert count(migrated_db.engine, "approvals") == 4

    with migrated_db.engine.connect() as connection:
        statuses = (
            connection.execute(text("SELECT status, count(*) AS n FROM requests GROUP BY status"))
            .mappings()
            .all()
        )
        hr_request = (
            connection.execute(
                text(
                    "SELECT r.status, r.current_approver_user_id, a.approver_user_id, "
                    "a.status AS approval_status "
                    "FROM requests r JOIN approvals a ON a.request_id = r.id "
                    "WHERE r.request_no = 'REQ-2026-0006'"
                )
            )
            .mappings()
            .one()
        )
        delegated = (
            connection.execute(
                text(
                    "SELECT approver_user_id, delegated_from_user_id FROM approvals "
                    "WHERE request_id = (SELECT id FROM requests WHERE request_no = 'REQ-2026-0005')"
                )
            )
            .mappings()
            .one()
        )

    assert {row.status: row.n for row in statuses} == {
        "cancelled": 1,
        "draft": 1,
        "materialized": 4,
        "needs_doc": 1,
        "pending_director": 1,
        "pending_manager": 1,
        "recorded": 1,
        "vetoed": 1,
    }
    assert hr_request.status == "materialized"
    assert hr_request.current_approver_user_id is None
    assert str(hr_request.approver_user_id) == "05000000-0000-4000-8000-000000000001"
    assert hr_request.approval_status == "approved"
    assert str(delegated.approver_user_id) == "05000000-0000-4000-8000-000000000001"
    assert str(delegated.delegated_from_user_id) == "05000000-0000-4000-8000-000000000002"


def test_requests_and_approvals_match_spec_06(migrated_db: MigratedDb) -> None:
    seed_all(migrated_db.engine)
    spec = yaml.safe_load((Path(__file__).resolve().parents[2] / "SPEC/06_SEED.yaml").read_text())
    spec_seed = spec["seed"]

    with migrated_db.engine.connect() as connection:
        actual = {
            "approval_policies": connection.execute(text("SELECT * FROM approval_policies"))
            .mappings()
            .all(),
            "requests": connection.execute(text("SELECT * FROM requests")).mappings().all(),
            "approvals": connection.execute(text("SELECT * FROM approvals")).mappings().all(),
        }

    assert len(actual["approval_policies"]) == 1
    assert len(actual["requests"]) == 11
    assert len(actual["approvals"]) == 4
    for table, key in (
        ("approval_policies", "id"),
        ("requests", "id"),
        ("approvals", "id"),
    ):
        _assert_rows_match_spec(
            [dict(row) for row in actual[table]],
            spec_seed[table],
            key,
            SPEC_COLUMNS[table],
        )


def test_seed_reuses_existing_leave_and_availability_ids(migrated_db: MigratedDb) -> None:
    existing_balance = uuid4()
    existing_coverage = uuid4()
    existing_blackout = uuid4()
    existing_absence_type = uuid4()
    existing_schedule = uuid4()
    existing_employee = uuid4()
    with migrated_db.engine.begin() as connection:
        connection.execute(
            insert(organizations).values(
                id=ORG_ID,
                code="STAFFLOOP-DEMO",
                name="Demo",
                legal_name="Demo SRL",
                country_code="MD",
            )
        )
        connection.execute(
            insert(org_units).values(
                [
                    {
                        "id": MGMT_UNIT_ID,
                        "organization_id": ORG_ID,
                        "code": "MGMT",
                        "name": "Management",
                        "unit_type": "company",
                        "path": f"/{MGMT_UNIT_ID}/",
                        "is_active": True,
                    },
                    {
                        "id": DOCS_UNIT_ID,
                        "organization_id": ORG_ID,
                        "code": "DOCS",
                        "name": "Document Services",
                        "unit_type": "department",
                        "parent_id": MGMT_UNIT_ID,
                        "path": f"/{MGMT_UNIT_ID}/{DOCS_UNIT_ID}/",
                        "is_active": True,
                    },
                ]
            )
        )
        connection.execute(
            insert(people).values(
                id=person_id(1),
                organization_id=ORG_ID,
                first_name="Andrei",
                last_name="Rusu",
                locale="ru",
                email="andrei.rusu@example.invalid",
            )
        )
        connection.execute(
            insert(work_schedules).values(
                id=existing_schedule,
                organization_id=ORG_ID,
                code="SCH-STD-5-2",
                name="Existing schedule",
                kind="weekly",
                timezone="Europe/Chisinau",
                weekly_hours=40,
                workdays=[1, 2, 3, 4, 5],
                daily_hours=8,
                break_minutes=60,
                fte=1,
                is_active=True,
                effective_from=date(2026, 1, 1),
            )
        )
        connection.execute(
            insert(employees).values(
                id=existing_employee,
                organization_id=ORG_ID,
                person_id=person_id(1),
                employee_no="EMP-0001",
                org_unit_id=MGMT_UNIT_ID,
                status="active",
                hire_date=date(2019, 2, 1),
                fte=1,
                schedule_id=existing_schedule,
            )
        )
        type_row = absence_type_rows(ORG_ID)[0]
        type_row["id"] = existing_absence_type
        connection.execute(insert(absence_types).values(**type_row))
        connection.execute(
            insert(leave_balances).values(
                id=existing_balance,
                organization_id=ORG_ID,
                employee_id=existing_employee,
                absence_type_id=existing_absence_type,
                period_year=2026,
                unit="calendar_days",
                entitlement_days=28,
                carried_over_days=0,
                used_days=6,
                pending_days=0,
                adjustment_days=0,
            )
        )
        connection.execute(
            insert(coverage_requirements).values(
                id=existing_coverage,
                organization_id=ORG_ID,
                org_unit_id=DOCS_UNIT_ID,
                code="COV-DOCS-SPEC",
                name="Existing coverage",
                scope="role",
                applies_to_role="document_specialist",
                minimum_staff=2,
                minimum_fte=0,
                severity="hard",
                is_active=True,
                effective_from=date(2026, 1, 1),
            )
        )
        connection.execute(
            insert(blackout_periods).values(
                id=existing_blackout,
                organization_id=ORG_ID,
                code="BO-2026-YEAREND",
                name="Existing blackout",
                starts_on=date(2026, 12, 21),
                ends_on=date(2027, 1, 10),
                reason="Existing",
                affects_absence_types=["annual"],
                blocks_auto_approval=True,
                allows_exceptions=True,
            )
        )

    seed_all(migrated_db.engine)

    with migrated_db.engine.connect() as connection:
        balance = connection.execute(
            text("SELECT id FROM leave_balances WHERE employee_id = :employee"),
            {"employee": existing_employee},
        ).scalar_one()
        coverage = connection.execute(
            text("SELECT id FROM coverage_requirements WHERE code = 'COV-DOCS-SPEC'")
        ).scalar_one()
        blackout = connection.execute(
            text("SELECT id FROM blackout_periods WHERE code = 'BO-2026-YEAREND'")
        ).scalar_one()
    assert balance == existing_balance
    assert coverage == existing_coverage
    assert blackout == existing_blackout
    assert count(migrated_db.engine, "leave_balances") == 15
    assert count(migrated_db.engine, "coverage_requirements") == 4
    assert count(migrated_db.engine, "blackout_periods") == 2


def test_seed_reuses_existing_policy_id_for_requests(migrated_db: MigratedDb) -> None:
    existing_policy = uuid4()
    with migrated_db.engine.begin() as connection:
        connection.execute(
            insert(organizations).values(
                id=ORG_ID,
                code="STAFFLOOP-DEMO",
                name="Demo",
                legal_name="Demo SRL",
                country_code="MD",
            )
        )
        connection.execute(
            insert(approval_policies).values(
                id=existing_policy,
                organization_id=ORG_ID,
                code="leave_approval",
                name="Existing policy",
                domain="leave",
                version_no=1,
                effective_from=date(2026, 1, 1),
                verify=False,
                pending_reform=False,
            )
        )

    seed_all(migrated_db.engine)

    with migrated_db.engine.connect() as connection:
        policy_id = connection.execute(
            text("SELECT id FROM approval_policies WHERE code = 'leave_approval'")
        ).scalar_one()
        request_policies = set(
            connection.execute(text("SELECT DISTINCT policy_id FROM requests")).scalars()
        )
    assert policy_id == existing_policy
    assert request_policies == {existing_policy}
    assert count(migrated_db.engine, "approval_policies") == 1
    assert count(migrated_db.engine, "requests") == 11


def test_seed_reuses_existing_request_and_approval_ids(migrated_db: MigratedDb) -> None:
    existing_request = uuid4()
    existing_approval = uuid4()
    existing_absence_type = uuid4()
    existing_schedule = uuid4()
    existing_employee = uuid4()
    existing_user = uuid4()
    with migrated_db.engine.begin() as connection:
        connection.execute(
            insert(organizations).values(
                id=ORG_ID,
                code="STAFFLOOP-DEMO",
                name="Demo",
                legal_name="Demo SRL",
                country_code="MD",
            )
        )
        connection.execute(
            insert(org_units).values(
                id=MGMT_UNIT_ID,
                organization_id=ORG_ID,
                code="MGMT",
                name="Management",
                unit_type="company",
                path=f"/{MGMT_UNIT_ID}/",
                is_active=True,
            )
        )
        connection.execute(
            insert(people).values(
                id=person_id(1),
                organization_id=ORG_ID,
                first_name="Andrei",
                last_name="Rusu",
                locale="ru",
                email="andrei.rusu@example.invalid",
            )
        )
        connection.execute(
            insert(users).values(
                id=existing_user,
                organization_id=ORG_ID,
                person_id=person_id(1),
                status="active",
                is_demo=True,
            )
        )
        connection.execute(
            insert(work_schedules).values(
                id=existing_schedule,
                organization_id=ORG_ID,
                code="SCH-STD-5-2",
                name="Existing schedule",
                kind="weekly",
                timezone="Europe/Chisinau",
                weekly_hours=40,
                workdays=[1, 2, 3, 4, 5],
                daily_hours=8,
                break_minutes=60,
                fte=1,
                is_active=True,
                effective_from=date(2026, 1, 1),
            )
        )
        connection.execute(
            insert(employees).values(
                id=existing_employee,
                organization_id=ORG_ID,
                person_id=person_id(1),
                employee_no="EMP-0001",
                org_unit_id=MGMT_UNIT_ID,
                status="active",
                hire_date=date(2019, 2, 1),
                fte=1,
                schedule_id=existing_schedule,
            )
        )
        type_row = absence_type_rows(ORG_ID)[0]
        type_row["id"] = existing_absence_type
        connection.execute(insert(absence_types).values(**type_row))
        connection.execute(
            insert(requests).values(
                id=existing_request,
                organization_id=ORG_ID,
                request_no="REQ-2026-0001",
                request_type="absence",
                absence_type_id=existing_absence_type,
                subject_employee_id=existing_employee,
                requested_by_user_id=existing_user,
                created_by_user_id=existing_user,
                org_unit_id=MGMT_UNIT_ID,
                status="draft",
            )
        )
        connection.execute(
            insert(approvals).values(
                id=existing_approval,
                request_id=existing_request,
                step_no=1,
                approver_user_id=existing_user,
                is_fallback=False,
                status="pending",
            )
        )

    seed_all(migrated_db.engine)

    with migrated_db.engine.connect() as connection:
        request = connection.execute(
            text("SELECT id, policy_id FROM requests WHERE request_no = 'REQ-2026-0001'")
        ).one()
        approval = connection.execute(
            text("SELECT id, request_id FROM approvals WHERE id = :id"), {"id": existing_approval}
        ).one()
    assert request.id == existing_request
    assert request.policy_id is not None
    assert approval.id == existing_approval
    assert approval.request_id == existing_request
    assert count(migrated_db.engine, "requests") == 11
    assert count(migrated_db.engine, "approvals") == 4


def test_seed_loads_absences_including_hr_maternity(migrated_db: MigratedDb) -> None:
    report = seed_all(migrated_db.engine)

    assert report.absences == 5
    assert count(migrated_db.engine, "absences") == 5
    assert count(migrated_db.engine, "requisitions") == 1
    assert count(migrated_db.engine, "candidates") == 3
    assert count(migrated_db.engine, "interviews") == 1
    assert count(migrated_db.engine, "scorecards") == 2
    assert count(migrated_db.engine, "notice_rules") == 5
    assert count(migrated_db.engine, "compensation_rules") == 2
    assert count(migrated_db.engine, "offboarding_cases") == 1
    assert count(migrated_db.engine, "lifecycle_tasks") == 6
    with migrated_db.engine.connect() as connection:
        statuses = (
            connection.execute(text("SELECT status, count(*) AS n FROM absences GROUP BY status"))
            .mappings()
            .all()
        )
        maternity = (
            connection.execute(
                text(
                    "SELECT a.days_count, a.working_days_count, a.document_id, "
                    "a.coverage_snapshot, a.recorded_by_user_id "
                    "FROM absences a JOIN employees e ON e.id = a.employee_id "
                    "JOIN absence_types t ON t.id = a.absence_type_id "
                    "WHERE e.employee_no = 'EMP-0002' AND t.code = 'maternity'"
                )
            )
            .mappings()
            .one()
        )
        sick = (
            connection.execute(
                text(
                    "SELECT a.pay_split FROM absences a "
                    "JOIN absence_types t ON t.id = a.absence_type_id "
                    "WHERE t.code = 'sick'"
                )
            )
            .mappings()
            .one()
        )

    assert {row.status: row.n for row in statuses} == {"active": 2, "planned": 3}
    assert maternity.days_count == Decimal("126.00")
    assert maternity.working_days_count == Decimal("86.00")
    assert str(maternity.document_id) == "1f000000-0000-4000-8000-000000000001"
    assert maternity.coverage_snapshot["severity"] == "soft"
    assert str(maternity.recorded_by_user_id) == "05000000-0000-4000-8000-000000000002"
    assert sick.pay_split["employer_days"] == 5
    assert sick.pay_split["cnas_days"] == 0


def test_absences_match_spec_06(migrated_db: MigratedDb) -> None:
    seed_all(migrated_db.engine)
    spec = yaml.safe_load((Path(__file__).resolve().parents[2] / "SPEC/06_SEED.yaml").read_text())
    spec_seed = spec["seed"]

    with migrated_db.engine.connect() as connection:
        actual = connection.execute(text("SELECT * FROM absences")).mappings().all()

    assert len(actual) == 5
    _assert_rows_match_spec(
        [dict(row) for row in actual],
        spec_seed["absences"],
        "id",
        SPEC_COLUMNS["absences"],
    )


def test_maternity_document_matches_spec_06(migrated_db: MigratedDb) -> None:
    seed_all(migrated_db.engine)
    spec = yaml.safe_load((Path(__file__).resolve().parents[2] / "SPEC/06_SEED.yaml").read_text())
    spec_seed = spec["seed"]

    with migrated_db.engine.connect() as connection:
        templates = (
            connection.execute(
                text("SELECT * FROM document_templates WHERE id = :id"),
                {"id": "20000000-0000-4000-8000-000000000008"},
            )
            .mappings()
            .all()
        )
        documents = (
            connection.execute(
                text("SELECT * FROM documents WHERE id = :id"),
                {"id": "1f000000-0000-4000-8000-000000000001"},
            )
            .mappings()
            .all()
        )

    assert len(templates) == 1
    assert len(documents) == 1
    _assert_rows_match_spec(
        [dict(row) for row in templates],
        [spec_seed["document_templates"][7]],
        "id",
        SPEC_COLUMNS["document_templates"],
    )
    _assert_rows_match_spec(
        [dict(row) for row in documents],
        [spec_seed["documents"][0]],
        "id",
        SPEC_COLUMNS["documents"],
    )


def test_seed_reuses_existing_document_and_absence_ids(migrated_db: MigratedDb) -> None:
    existing_template = uuid4()
    existing_document = uuid4()
    existing_absence = uuid4()
    existing_employee = uuid4()
    existing_user = uuid4()
    existing_absence_type = uuid4()
    existing_request = uuid4()
    existing_schedule = uuid4()
    with migrated_db.engine.begin() as connection:
        connection.execute(
            insert(organizations).values(
                id=ORG_ID,
                code="STAFFLOOP-DEMO",
                name="Demo",
                legal_name="Demo SRL",
                country_code="MD",
            )
        )
        connection.execute(
            insert(org_units).values(
                id=DOCS_UNIT_ID,
                organization_id=ORG_ID,
                code="DOCS",
                name="Document Services",
                unit_type="department",
                path=f"/{DOCS_UNIT_ID}/",
                is_active=True,
            )
        )
        connection.execute(
            insert(people).values(
                id=person_id(2),
                organization_id=ORG_ID,
                first_name="Maria",
                last_name="Ionescu",
                locale="ru",
                email="maria.ionescu@example.invalid",
            )
        )
        connection.execute(
            insert(users).values(
                id=existing_user,
                organization_id=ORG_ID,
                person_id=person_id(2),
                status="active",
                is_demo=True,
            )
        )
        connection.execute(
            insert(work_schedules).values(
                id=existing_schedule,
                organization_id=ORG_ID,
                code="SCH-STD-5-2",
                name="Existing schedule",
                kind="weekly",
                timezone="Europe/Chisinau",
                weekly_hours=40,
                workdays=[1, 2, 3, 4, 5],
                daily_hours=8,
                break_minutes=60,
                fte=1,
                is_active=True,
                effective_from=date(2026, 1, 1),
            )
        )
        connection.execute(
            insert(employees).values(
                id=existing_employee,
                organization_id=ORG_ID,
                person_id=person_id(2),
                employee_no="EMP-0002",
                org_unit_id=DOCS_UNIT_ID,
                status="active",
                hire_date=date(2020, 9, 1),
                fte=1,
                schedule_id=existing_schedule,
            )
        )
        type_row = absence_type_rows(ORG_ID)[3]
        type_row["id"] = existing_absence_type
        connection.execute(insert(absence_types).values(**type_row))
        connection.execute(
            insert(approval_policies).values(
                id=uuid4(),
                organization_id=ORG_ID,
                code="leave_approval",
                name="Policy",
                domain="leave",
                version_no=1,
                effective_from=date(2026, 1, 1),
                verify=False,
                pending_reform=False,
            )
        )
        connection.execute(
            insert(requests).values(
                id=existing_request,
                organization_id=ORG_ID,
                request_no="REQ-2026-0001",
                request_type="absence",
                absence_type_id=existing_absence_type,
                subject_employee_id=existing_employee,
                requested_by_user_id=existing_user,
                created_by_user_id=existing_user,
                org_unit_id=DOCS_UNIT_ID,
                status="draft",
            )
        )
        connection.execute(
            insert(document_templates).values(
                id=existing_template,
                organization_id=ORG_ID,
                family="ordin",
                locale="ro",
                template_version=1,
                storage_key="templates/documents/ordin/ro/v1.docx",
                file_name="ordin_ro_v1.docx",
                sha256="572903e7c8f1616787654a78a06e0ed18d05788e4b556f5d1c1429bb21179e35",
                fields={"required": []},
                is_active=True,
            )
        )
        connection.execute(
            insert(documents).values(
                id=existing_document,
                organization_id=ORG_ID,
                family="ordin",
                order_type="maternity",
                locale="ro",
                template_id=existing_template,
                template_version=1,
                template_sha256=(
                    "572903e7c8f1616787654a78a06e0ed18d05788e4b556f5d1c1429bb21179e35"
                ),
                status="draft",
                doc_number="ORD-2026-0041",
                employee_id=existing_employee,
                request_id=existing_request,
            )
        )
        connection.execute(
            insert(absences).values(
                id=existing_absence,
                organization_id=ORG_ID,
                employee_id=existing_employee,
                absence_type_id=existing_absence_type,
                request_id=existing_request,
                status="planned",
                starts_on=date(2026, 4, 2),
                ends_on=date(2026, 8, 5),
                unit="calendar_days",
                days_count=126,
                working_days_count=86,
                hours_count=0,
            )
        )

    seed_all(migrated_db.engine)

    with migrated_db.engine.connect() as connection:
        template = connection.execute(
            text("SELECT id FROM document_templates WHERE family = 'ordin' AND locale = 'ro'")
        ).scalar_one()
        document = connection.execute(
            text(
                "SELECT id, template_id, sha256, storage_key FROM documents "
                "WHERE doc_number = 'ORD-2026-0041'"
            )
        ).one()
        absence = connection.execute(
            text(
                "SELECT id, document_id, status, coverage_snapshot FROM absences "
                "WHERE employee_id = :employee"
            ),
            {"employee": existing_employee},
        ).one()
    assert template == existing_template
    assert document.id == existing_document
    assert document.template_id == existing_template
    assert document.sha256 == "0273610eccb320884bbb950fe8b141a8065b5d4267103d46657e30efdd8b22b8"
    assert document.storage_key == "var/documents/2026/ORD-2026-0041-ro.docx"
    assert absence.id == existing_absence
    assert absence.document_id == existing_document
    assert absence.status == "active"
    assert absence.coverage_snapshot["severity"] == "soft"
    assert count(migrated_db.engine, "document_templates") == 1
    assert count(migrated_db.engine, "documents") == 1
    assert count(migrated_db.engine, "absences") == 5


def test_hiring_rows_match_spec_06(migrated_db: MigratedDb) -> None:
    seed_all(migrated_db.engine)
    spec = yaml.safe_load((Path(__file__).resolve().parents[2] / "SPEC/06_SEED.yaml").read_text())
    spec_seed = spec["seed"]

    with migrated_db.engine.connect() as connection:
        actual = {
            "requisitions": connection.execute(text("SELECT * FROM requisitions")).mappings().all(),
            "candidates": connection.execute(text("SELECT * FROM candidates")).mappings().all(),
            "interviews": connection.execute(text("SELECT * FROM interviews")).mappings().all(),
            "scorecards": connection.execute(text("SELECT * FROM scorecards")).mappings().all(),
        }

    assert len(actual["requisitions"]) == 1
    assert len(actual["candidates"]) == 3
    assert len(actual["interviews"]) == 1
    assert len(actual["scorecards"]) == 2
    for table, key in (
        ("requisitions", "id"),
        ("candidates", "id"),
        ("interviews", "id"),
        ("scorecards", "id"),
    ):
        _assert_rows_match_spec(
            [dict(row) for row in actual[table]],
            spec_seed[table],
            key,
            SPEC_COLUMNS[table],
        )


def test_candidate_persons_match_spec_06(migrated_db: MigratedDb) -> None:
    seed_all(migrated_db.engine)
    spec = yaml.safe_load((Path(__file__).resolve().parents[2] / "SPEC/06_SEED.yaml").read_text())
    spec_people = [row for row in spec["seed"]["people"] if int(row["id"][-12:]) >= 15]
    with migrated_db.engine.connect() as connection:
        actual = (
            connection.execute(
                text("SELECT * FROM people WHERE id IN (:a, :b, :c)"),
                {
                    "a": "04000000-0000-4000-8000-000000000015",
                    "b": "04000000-0000-4000-8000-000000000016",
                    "c": "04000000-0000-4000-8000-000000000017",
                },
            )
            .mappings()
            .all()
        )
    assert len(actual) == 3
    _assert_rows_match_spec(
        [dict(row) for row in actual],
        spec_people,
        "id",
        SPEC_COLUMNS["people"],
    )


def test_seed_reuses_existing_hiring_ids(migrated_db: MigratedDb) -> None:
    existing_requisition = uuid4()
    existing_candidate = uuid4()
    existing_interview = uuid4()
    existing_employee = uuid4()
    existing_user = uuid4()
    existing_schedule = uuid4()
    with migrated_db.engine.begin() as connection:
        connection.execute(
            insert(organizations).values(
                id=ORG_ID,
                code="STAFFLOOP-DEMO",
                name="Demo",
                legal_name="Demo SRL",
                country_code="MD",
            )
        )
        connection.execute(
            insert(org_units).values(
                id=DOCS_UNIT_ID,
                organization_id=ORG_ID,
                code="DOCS",
                name="Document Services",
                unit_type="department",
                path=f"/{DOCS_UNIT_ID}/",
                is_active=True,
            )
        )
        connection.execute(
            insert(people).values(
                id=person_id(1),
                organization_id=ORG_ID,
                first_name="Andrei",
                last_name="Rusu",
                locale="ru",
                email="andrei.rusu@example.invalid",
            )
        )
        connection.execute(
            insert(users).values(
                id=existing_user,
                organization_id=ORG_ID,
                person_id=person_id(1),
                status="active",
                is_demo=True,
            )
        )
        connection.execute(
            insert(work_schedules).values(
                id=existing_schedule,
                organization_id=ORG_ID,
                code="SCH-STD-5-2",
                name="Existing schedule",
                kind="weekly",
                timezone="Europe/Chisinau",
                weekly_hours=40,
                workdays=[1, 2, 3, 4, 5],
                daily_hours=8,
                break_minutes=60,
                fte=1,
                is_active=True,
                effective_from=date(2026, 1, 1),
            )
        )
        connection.execute(
            insert(employees).values(
                id=existing_employee,
                organization_id=ORG_ID,
                person_id=person_id(1),
                employee_no="EMP-0004",
                org_unit_id=DOCS_UNIT_ID,
                status="active",
                hire_date=date(2018, 6, 15),
                fte=1,
                schedule_id=existing_schedule,
            )
        )
        connection.execute(
            insert(requisitions).values(
                id=existing_requisition,
                organization_id=ORG_ID,
                org_unit_id=DOCS_UNIT_ID,
                code="VAC-2026-001",
                title="Existing requisition",
                headcount=1,
                term_type="fixed_term",
                fte=1,
                salary_min=1,
                salary_max=2,
                currency="MDL",
                reason="replacement",
                target_start_date=date(2026, 7, 1),
                hiring_manager_employee_id=existing_employee,
                requested_by_user_id=existing_user,
            )
        )
        connection.execute(
            insert(candidates).values(
                id=existing_candidate,
                organization_id=ORG_ID,
                requisition_id=existing_requisition,
                first_name="Alexandru",
                last_name="Ursu",
                email="alexandru.ursu@example.invalid",
                status="interview",
                applied_at=datetime(2026, 5, 26, 10, 15, tzinfo=UTC),
            )
        )
        connection.execute(
            insert(interviews).values(
                id=existing_interview,
                organization_id=ORG_ID,
                candidate_id=existing_candidate,
                requisition_id=existing_requisition,
                round=1,
                duration_minutes=60,
                mode="video",
                interviewer_employee_ids=[existing_employee],
            )
        )

    seed_all(migrated_db.engine)

    with migrated_db.engine.connect() as connection:
        requisition = connection.execute(
            text("SELECT id FROM requisitions WHERE code = 'VAC-2026-001'")
        ).scalar_one()
        candidate = connection.execute(
            text(
                "SELECT id, requisition_id FROM candidates "
                "WHERE email = 'alexandru.ursu@example.invalid'"
            )
        ).one()
        interview = connection.execute(
            text("SELECT id, candidate_id, requisition_id FROM interviews WHERE id = :id"),
            {"id": existing_interview},
        ).one()
    assert requisition == existing_requisition
    assert candidate.id == existing_candidate
    assert candidate.requisition_id == existing_requisition
    assert interview.id == existing_interview
    assert interview.candidate_id == existing_candidate
    assert interview.requisition_id == existing_requisition
    assert count(migrated_db.engine, "requisitions") == 1
    assert count(migrated_db.engine, "candidates") == 3
    assert count(migrated_db.engine, "interviews") == 1
    assert count(migrated_db.engine, "scorecards") == 2
    assert count(migrated_db.engine, "notice_rules") == 5
    assert count(migrated_db.engine, "compensation_rules") == 2
    assert count(migrated_db.engine, "offboarding_cases") == 1
    assert count(migrated_db.engine, "lifecycle_tasks") == 6


def test_seeded_offboarding_matches_spec_06(migrated_db: MigratedDb) -> None:
    seed_all(migrated_db.engine)
    spec = yaml.safe_load((Path(__file__).resolve().parents[2] / "SPEC/06_SEED.yaml").read_text())
    spec_seed = spec["seed"]

    with migrated_db.engine.connect() as connection:
        actual = {
            table: connection.execute(text(f"SELECT * FROM {table}")).mappings().all()
            for table in (
                "notice_rules",
                "compensation_rules",
                "offboarding_cases",
                "lifecycle_tasks",
            )
        }

    assert len(actual["notice_rules"]) == 5
    assert len(actual["offboarding_cases"]) == 1
    for table in ("notice_rules", "compensation_rules", "offboarding_cases", "lifecycle_tasks"):
        _assert_rows_match_spec(
            [dict(row) for row in actual[table]],
            spec_seed[table],
            "id",
            SPEC_COLUMNS[table],
        )
