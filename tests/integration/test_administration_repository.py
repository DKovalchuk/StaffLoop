"""Role, permission and assignment persistence round-trips."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from staffloop.domain.administration.assignment import AssignmentScope, UserRoleAssignment
from staffloop.domain.administration.role import Role, RoleScopeKind
from staffloop.domain.shared.errors import ConcurrencyConflict
from staffloop.infrastructure.db.repositories.administration import (
    SqlRoleRepository,
    SqlUserRoleAssignmentRepository,
)
from tests.integration.support import MigratedDb

pytestmark = pytest.mark.integration

NOW = datetime(2026, 6, 15, 9, 0, tzinfo=UTC)
ORG = UUID("12000000-0000-4000-8000-000000000001")
USER = UUID("12000000-0000-4000-8000-000000000002")


def seed_permissions(engine: object) -> None:
    permissions = [
        ("employee.self.read", "employee", "self.read"),
        ("leave.request.decide", "leave", "request.decide"),
        ("calendar.read_company", "calendar", "read_company"),
    ]
    with engine.begin() as connection:  # type: ignore[attr-defined]
        connection.execute(
            text(
                "INSERT INTO organizations (id, code, name, legal_name, country_code) "
                "VALUES (:id, 'ORG-RBAC', 'StaffLoop', 'StaffLoop SRL', 'MD')"
            ),
            {"id": ORG},
        )
        connection.execute(
            text(
                "INSERT INTO people (id, organization_id, first_name, last_name, locale) "
                "VALUES (:id, :org, 'Test', 'Manager', 'ru')"
            ),
            {"id": USER, "org": ORG},
        )
        connection.execute(
            text(
                "INSERT INTO users (id, organization_id, person_id, status) "
                "VALUES (:id, :org, :person, 'active')"
            ),
            {"id": USER, "org": ORG, "person": USER},
        )
        connection.execute(
            text(
                "INSERT INTO auth_identities "
                "(id, organization_id, user_id, provider, issuer, subject, email_at_provider, "
                "email_verified) "
                "VALUES (:id, :org, :user, 'local', 'staffloop', 'manager@example.invalid', "
                "'manager@example.invalid', true)"
            ),
            {"id": uuid4(), "org": ORG, "user": USER},
        )
        for code, resource, action in permissions:
            connection.execute(
                text(
                    "INSERT INTO permissions (code, resource, action) "
                    "VALUES (:code, :resource, :action)"
                ),
                {"code": code, "resource": resource, "action": action},
            )


def make_role() -> Role:
    return Role.create(
        role_id=uuid4(),
        organization_id=ORG,
        code="manager",
        scope_kind=RoleScopeKind.ORG_UNIT_SUBTREE,
        rank=20,
        is_system=True,
        permission_codes={"employee.self.read", "leave.request.decide"},
    )


def test_role_round_trip_permission_sync_and_optimistic_lock(migrated_db: MigratedDb) -> None:
    seed_permissions(migrated_db.engine)
    role = make_role()

    employee = Role.create(
        role_id=uuid4(),
        organization_id=ORG,
        code="employee",
        scope_kind=RoleScopeKind.SELF,
        rank=10,
        is_system=True,
        permission_codes={"employee.self.read"},
    )
    with Session(migrated_db.engine) as session, session.begin():
        repository = SqlRoleRepository(session)
        repository.add(role)
        repository.add(employee)

    with Session(migrated_db.engine) as session:
        loaded = SqlRoleRepository(session).get(role.id)
        by_code = SqlRoleRepository(session).get_by_code(ORG, "manager")
        listed = SqlRoleRepository(session).list_for_organization(ORG)
        assert SqlRoleRepository(session).get(uuid4()) is None
        assert SqlRoleRepository(session).get_by_code(ORG, "missing") is None
    assert loaded is not None
    assert by_code is not None
    assert loaded.permission_codes == {"employee.self.read", "leave.request.decide"}
    assert loaded.scope_kind is RoleScopeKind.ORG_UNIT_SUBTREE
    assert [item.code for item in listed] == ["employee", "manager"]
    assert listed[1].permission_codes == {"employee.self.read", "leave.request.decide"}

    loaded.grant_permission("calendar.read_company", now=NOW)
    loaded.revoke_permission("leave.request.decide", now=NOW)
    with Session(migrated_db.engine) as session, session.begin():
        SqlRoleRepository(session).save(loaded, expected_version=0)

    with Session(migrated_db.engine) as session:
        reloaded = SqlRoleRepository(session).get(role.id)
        assert reloaded is not None
        assert reloaded.permission_codes == {"employee.self.read", "calendar.read_company"}
        assert reloaded.version == 2
        with pytest.raises(ConcurrencyConflict):
            SqlRoleRepository(session).save(reloaded, expected_version=0)


def test_assignment_round_trip_and_revoke(migrated_db: MigratedDb) -> None:
    seed_permissions(migrated_db.engine)
    role = make_role()
    with Session(migrated_db.engine) as session, session.begin():
        SqlRoleRepository(session).add(role)

    assignment = UserRoleAssignment.grant(
        assignment_id=uuid4(),
        user_id=USER,
        role_id=role.id,
        scope_type=AssignmentScope.COMPANY,
        valid_from=NOW,
    )
    with Session(migrated_db.engine) as session, session.begin():
        SqlUserRoleAssignmentRepository(session).add(assignment)

    with Session(migrated_db.engine) as session:
        loaded = SqlUserRoleAssignmentRepository(session).get(assignment.id)
        assert SqlUserRoleAssignmentRepository(session).get(uuid4()) is None
    assert loaded is not None
    assert loaded.scope_type is AssignmentScope.COMPANY
    assert loaded.is_active_at(NOW + timedelta(days=1))

    loaded.revoke(at=NOW + timedelta(days=2))
    with Session(migrated_db.engine) as session, session.begin():
        SqlUserRoleAssignmentRepository(session).save(loaded, expected_version=0)

    with Session(migrated_db.engine) as session:
        reloaded = SqlUserRoleAssignmentRepository(session).get(assignment.id)
        assert reloaded is not None
        assert not reloaded.is_active_at(NOW + timedelta(days=2))
        with pytest.raises(ConcurrencyConflict):
            SqlUserRoleAssignmentRepository(session).save(reloaded, expected_version=0)
