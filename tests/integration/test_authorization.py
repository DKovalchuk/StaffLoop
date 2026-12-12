"""RBAC, ABAC, SoD, delegation and routing against the seeded organisation (AC-09/AC-06)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from staffloop.application.identity.access_control import AuthorizationService
from staffloop.application.ports.identity import AuthenticationFailed
from staffloop.bootstrap.seed import seed_all
from staffloop.bootstrap.seed.absences import DELEGATION_ID
from staffloop.bootstrap.seed.employment import employee_id
from staffloop.bootstrap.seed.personas import ORG_ID, ROLE_IDS, user_id
from staffloop.core.clock import FixedClock
from staffloop.domain.administration.assignment import AssignmentScope, UserRoleAssignment
from staffloop.domain.administration.role import Role, RoleScopeKind
from staffloop.domain.identity_access.access import AuthorizationDenied
from staffloop.domain.identity_access.delegation import (
    DelegationReason,
    DelegationRule,
    DelegationScope,
)
from staffloop.infrastructure.db.repositories.administration import (
    SqlRoleRepository,
    SqlUserRoleAssignmentRepository,
)
from staffloop.infrastructure.db.repositories.delegation import SqlDelegationRepository
from staffloop.infrastructure.db.repositories.user import SqlUserRepository
from staffloop.infrastructure.db.uow import SqlUnitOfWorkFactory
from tests.integration.support import MigratedDb

pytestmark = pytest.mark.integration

DEMO = datetime(2026, 6, 15, 9, 0, tzinfo=ZoneInfo("Europe/Chisinau"))
DEMO_UTC = datetime(2026, 6, 15, 6, 0, tzinfo=UTC)
DIRECTOR = 1
HR = 2
EMPLOYEE = 3
DOCS_MANAGER = 4
DOCS_EMPLOYEE = 5
DOCS_EMPLOYEE_2 = 6
ACCOUNTANT = 12
OWNER = 14
OTHER_MANAGER = 11


@pytest.fixture
def seeded(migrated_db: MigratedDb) -> MigratedDb:
    seed_all(migrated_db.engine)
    return migrated_db


def service(engine: object, *, now: datetime = DEMO) -> AuthorizationService:
    return AuthorizationService(
        SqlUnitOfWorkFactory(engine),  # type: ignore[arg-type]
        clock=FixedClock(now),
    )


def enable_user(engine: object, index: int, *, now: datetime = DEMO) -> None:
    with Session(engine) as session, session.begin():  # type: ignore[arg-type]
        repository = SqlUserRepository(session)
        user = repository.get(user_id(index))
        assert user is not None
        loaded = user.version
        user.enable(now=now)
        repository.save(user, expected_version=loaded)


def add_absence(engine: object, index: int) -> None:
    with engine.begin() as connection:  # type: ignore[attr-defined]
        type_id = connection.execute(
            text("SELECT id FROM absence_types WHERE code = 'annual'")
        ).scalar_one()
        connection.execute(
            text(
                "INSERT INTO absences "
                "(organization_id, employee_id, absence_type_id, status, starts_on, ends_on, "
                " unit, days_count) "
                "VALUES (:org, :employee, :type, 'active', DATE '2026-06-10', "
                " DATE '2026-06-25', 'calendar_days', 16)"
            ),
            {"org": ORG_ID, "employee": employee_id(index), "type": type_id},
        )


def latest_audit(engine: object) -> tuple[str | None, str, str | None, str | None]:
    with engine.connect() as connection:  # type: ignore[attr-defined]
        row = connection.execute(
            text(
                "SELECT actor_role, outcome, error_code, request_id FROM audit_logs "
                "ORDER BY chain_seq DESC LIMIT 1"
            )
        ).one()
    return row.actor_role, row.outcome, row.error_code, row.request_id


def test_manager_is_limited_to_the_org_unit_subtree(seeded: MigratedDb) -> None:
    auth = service(seeded.engine)

    auth.require_employee(
        user_id(DOCS_MANAGER),
        permission="leave.request.read_team",
        target_employee_id=employee_id(DOCS_EMPLOYEE),
    )
    with pytest.raises(AuthorizationDenied) as denied:
        auth.require_employee(
            user_id(DOCS_MANAGER),
            permission="leave.request.read_team",
            target_employee_id=employee_id(ACCOUNTANT),
            request_id="req-abac-0001",
        )
    assert denied.value.code == "not_found"
    assert denied.value.status == 404
    assert latest_audit(seeded.engine) == (
        "manager",
        "denied",
        "not_found",
        "req-abac-0001",
    )


def test_employee_self_scope_does_not_leak_other_employees(seeded: MigratedDb) -> None:
    auth = service(seeded.engine)

    auth.require_employee(
        user_id(EMPLOYEE),
        permission="employee.self.read",
        target_employee_id=employee_id(EMPLOYEE),
    )
    with pytest.raises(AuthorizationDenied) as denied:
        auth.require_employee(
            user_id(EMPLOYEE),
            permission="employee.self.read",
            target_employee_id=employee_id(DOCS_EMPLOYEE),
        )
    assert denied.value.code == "not_found"


def test_accountant_reads_finance_data_but_not_medical_details(seeded: MigratedDb) -> None:
    auth = service(seeded.engine)

    auth.require_employee(
        user_id(ACCOUNTANT),
        permission="absence.read",
        target_employee_id=employee_id(EMPLOYEE),
    )
    with pytest.raises(AuthorizationDenied) as denied:
        auth.require_employee(
            user_id(ACCOUNTANT),
            permission="absence.read_medical",
            target_employee_id=employee_id(EMPLOYEE),
        )
    assert denied.value.code == "forbidden"
    assert denied.value.status == 403
    assert latest_audit(seeded.engine)[:3] == ("accountant", "denied", "forbidden")


def test_nobody_approves_their_own_request(seeded: MigratedDb) -> None:
    auth = service(seeded.engine)

    with pytest.raises(AuthorizationDenied) as denied:
        auth.assert_decision(
            user_id(DOCS_MANAGER),
            requester_user_id=user_id(DOCS_MANAGER),
            routed_approver_user_id=user_id(DOCS_MANAGER),
            request_id="req-sod-0001",
        )
    assert denied.value.code == "sod_self_approval"
    assert latest_audit(seeded.engine) == (
        "manager",
        "denied",
        "sod_self_approval",
        "req-sod-0001",
    )


def test_director_request_requires_the_owner_and_hr_request_the_director(
    seeded: MigratedDb,
) -> None:
    enable_user(seeded.engine, HR)
    auth = service(seeded.engine)

    with pytest.raises(AuthorizationDenied) as owner_required:
        auth.assert_decision(
            user_id(DOCS_MANAGER),
            requester_user_id=user_id(DIRECTOR),
            routed_approver_user_id=user_id(DOCS_MANAGER),
        )
    assert owner_required.value.code == "sod_owner_required"

    with pytest.raises(AuthorizationDenied) as route_mismatch:
        auth.assert_decision(
            user_id(DOCS_MANAGER),
            requester_user_id=user_id(HR),
            routed_approver_user_id=user_id(DIRECTOR),
        )
    assert route_mismatch.value.code == "sod_route_mismatch"

    auth.assert_decision(
        user_id(DIRECTOR),
        requester_user_id=user_id(HR),
        routed_approver_user_id=user_id(DIRECTOR),
    )


def test_hr_request_cannot_be_decided_on_behalf_of_hr(seeded: MigratedDb) -> None:
    enable_user(seeded.engine, HR)
    auth = service(seeded.engine)

    with pytest.raises(AuthorizationDenied) as denied:
        auth.assert_decision(
            user_id(DIRECTOR),
            requester_user_id=user_id(HR),
            routed_approver_user_id=user_id(DIRECTOR),
            on_behalf_of_user_id=user_id(HR),
        )
    assert denied.value.code == "sod_self_approval"


def test_routing_follows_director_hr_manager_and_owner_rules(seeded: MigratedDb) -> None:
    enable_user(seeded.engine, HR)
    auth = service(seeded.engine)

    director_route = auth.route(user_id(DIRECTOR))
    assert director_route.approver_user_id == user_id(OWNER)
    assert director_route.source == "owner"

    hr_route = auth.route(user_id(HR))
    assert hr_route.approver_user_id == user_id(DIRECTOR)
    assert hr_route.source == "director"

    manager_route = auth.route(user_id(DOCS_MANAGER))
    assert manager_route.approver_user_id == user_id(DIRECTOR)

    employee_route = auth.route(user_id(DOCS_EMPLOYEE))
    assert employee_route.approver_user_id == user_id(DOCS_MANAGER)
    assert employee_route.source == "manager"


def test_absent_manager_falls_back_to_the_next_level(seeded: MigratedDb) -> None:
    add_absence(seeded.engine, DOCS_MANAGER)
    auth = service(seeded.engine)

    route = auth.route(user_id(DOCS_EMPLOYEE))

    assert route.approver_user_id == user_id(DIRECTOR)
    assert route.source == "manager_manager"
    assert route.fallback_path == ("manager", "manager_manager")


def test_absent_manager_with_delegation_routes_to_the_delegate(seeded: MigratedDb) -> None:
    with Session(seeded.engine) as session, session.begin():  # type: ignore[arg-type]
        SqlDelegationRepository(session).add(
            DelegationRule.create(
                delegation_id=UUID("11000000-0000-4000-8000-000000000099"),
                organization_id=ORG_ID,
                delegator_user_id=user_id(DOCS_MANAGER),
                delegate_user_id=user_id(DOCS_EMPLOYEE),
                scope=DelegationScope.ALL,
                reason_code=DelegationReason.VACATION,
                starts_at=DEMO_UTC - timedelta(days=1),
                ends_at=DEMO_UTC + timedelta(days=3),
                created_by_user_id=user_id(OWNER),
                now=DEMO_UTC - timedelta(days=1),
            )
        )
    add_absence(seeded.engine, DOCS_MANAGER)

    route = service(seeded.engine).route(user_id(DOCS_EMPLOYEE_2))

    assert route.approver_user_id == user_id(DOCS_EMPLOYEE)
    assert route.source == "delegation"


def test_owner_is_the_final_fallback(seeded: MigratedDb) -> None:
    add_absence(seeded.engine, DOCS_MANAGER)
    add_absence(seeded.engine, DIRECTOR)

    route = service(seeded.engine).route(user_id(DOCS_EMPLOYEE))

    assert route.approver_user_id == user_id(OWNER)
    assert route.source == "owner"
    assert route.fallback_path == ("manager", "manager_manager", "director")


def test_no_available_approver_never_auto_approves(seeded: MigratedDb) -> None:
    add_absence(seeded.engine, DOCS_MANAGER)
    add_absence(seeded.engine, DIRECTOR)
    with seeded.engine.begin() as connection:  # type: ignore[attr-defined]
        connection.execute(
            text("UPDATE users SET status = 'disabled', deactivated_at = now() WHERE id = :id"),
            {"id": user_id(OWNER)},
        )

    with pytest.raises(AuthorizationDenied) as denied:
        service(seeded.engine).route(user_id(DOCS_EMPLOYEE))
    assert denied.value.code == "approver_unavailable"
    assert denied.value.status == 409


def test_disabled_hr_delegation_still_grants_hr_work_to_the_director(
    seeded: MigratedDb,
) -> None:
    auth = service(seeded.engine)

    grant = auth.require(user_id(DIRECTOR), "absence.read_medical")
    assert DELEGATION_ID in {item.delegation_id for item in grant.delegated_grants}
    assert user_id(HR) in grant.delegated_user_ids

    after_window = AuthorizationService(
        SqlUnitOfWorkFactory(seeded.engine),  # type: ignore[arg-type]
        clock=FixedClock(datetime(2026, 9, 1, 9, 0, tzinfo=ZoneInfo("Europe/Chisinau"))),
    )
    with pytest.raises(AuthorizationDenied):
        after_window.require(user_id(DIRECTOR), "absence.read_medical")


def test_disabled_user_has_no_profile(seeded: MigratedDb) -> None:
    with pytest.raises(AuthenticationFailed) as denied:
        service(seeded.engine).profile(user_id(HR))
    assert denied.value.code == "user_disabled"
    assert denied.value.status == 403


def add_assignment(
    engine: object,
    *,
    user_index: int,
    role_id: UUID,
    scope_type: AssignmentScope,
    scope_id: UUID | None = None,
) -> None:
    with Session(engine) as session, session.begin():  # type: ignore[arg-type]
        SqlUserRoleAssignmentRepository(session).add(
            UserRoleAssignment.grant(
                assignment_id=uuid4(),
                user_id=user_id(user_index),
                role_id=role_id,
                scope_type=scope_type,
                valid_from=DEMO_UTC - timedelta(days=1),
                scope_id=scope_id,
            )
        )


def test_company_role_assigned_to_one_unit_is_narrowed(seeded: MigratedDb) -> None:
    add_assignment(
        seeded.engine,
        user_index=DOCS_EMPLOYEE,
        role_id=ROLE_IDS["hr"],
        scope_type=AssignmentScope.ORG_UNIT,
        scope_id=UUID("02000000-0000-4000-8000-000000000003"),
    )
    auth = service(seeded.engine)

    auth.require_employee(
        user_id(DOCS_EMPLOYEE),
        permission="absence.read_medical",
        target_employee_id=employee_id(DOCS_EMPLOYEE_2),
    )
    with pytest.raises(AuthorizationDenied) as denied:
        auth.require_employee(
            user_id(DOCS_EMPLOYEE),
            permission="absence.read_medical",
            target_employee_id=employee_id(ACCOUNTANT),
        )
    assert denied.value.code == "not_found"
    assert denied.value.status == 404


def test_company_assignment_cannot_widen_an_org_unit_role(seeded: MigratedDb) -> None:
    add_assignment(
        seeded.engine,
        user_index=EMPLOYEE,
        role_id=ROLE_IDS["manager"],
        scope_type=AssignmentScope.COMPANY,
    )
    auth = service(seeded.engine)

    with pytest.raises(AuthorizationDenied) as denied:
        auth.require_employee(
            user_id(EMPLOYEE),
            permission="leave.request.read_team",
            target_employee_id=employee_id(ACCOUNTANT),
        )
    assert denied.value.code == "not_found"


def test_permission_from_one_assignment_does_not_use_another_assignment_scope(
    seeded: MigratedDb,
) -> None:
    medical_role_id = UUID("2c000000-0000-4000-8000-0000000000a1")
    with Session(seeded.engine) as session, session.begin():  # type: ignore[arg-type]
        SqlRoleRepository(session).add(
            Role.create(
                role_id=medical_role_id,
                organization_id=ORG_ID,
                code="medical_reader",
                scope_kind=RoleScopeKind.SELF,
                rank=15,
                is_system=False,
                permission_codes={"absence.read_medical"},
            )
        )
    add_assignment(
        seeded.engine,
        user_index=DOCS_EMPLOYEE,
        role_id=medical_role_id,
        scope_type=AssignmentScope.SELF,
    )
    add_assignment(
        seeded.engine,
        user_index=DOCS_EMPLOYEE,
        role_id=ROLE_IDS["manager"],
        scope_type=AssignmentScope.ORG_UNIT,
        scope_id=UUID("02000000-0000-4000-8000-000000000003"),
    )
    auth = service(seeded.engine)

    with pytest.raises(AuthorizationDenied) as denied:
        auth.require_employee(
            user_id(DOCS_EMPLOYEE),
            permission="absence.read_medical",
            target_employee_id=employee_id(DOCS_EMPLOYEE_2),
        )
    assert denied.value.code == "not_found"


def test_routing_skips_an_absent_director_when_another_exists(seeded: MigratedDb) -> None:
    enable_user(seeded.engine, HR)
    with Session(seeded.engine) as session, session.begin():  # type: ignore[arg-type]
        session.execute(
            text(
                "INSERT INTO users (id, organization_id, person_id, status) "
                "VALUES (:id, :org, :person, 'active')"
            ),
            {
                "id": user_id(15),
                "org": ORG_ID,
                "person": "04000000-0000-4000-8000-000000000015",
            },
        )
        SqlUserRoleAssignmentRepository(session).add(
            UserRoleAssignment.grant(
                assignment_id=uuid4(),
                user_id=user_id(15),
                role_id=ROLE_IDS["director"],
                scope_type=AssignmentScope.COMPANY,
                valid_from=DEMO_UTC - timedelta(days=1),
            )
        )
    add_absence(seeded.engine, DIRECTOR)
    route = service(seeded.engine).route(user_id(HR))

    assert route.approver_user_id == user_id(15)
    assert route.source == "director"


def test_accountant_delegation_does_not_widen_medical_or_dossier_access(
    seeded: MigratedDb,
) -> None:
    with Session(seeded.engine) as session, session.begin():  # type: ignore[arg-type]
        SqlDelegationRepository(session).add(
            DelegationRule.create(
                delegation_id=uuid4(),
                organization_id=ORG_ID,
                delegator_user_id=user_id(HR),
                delegate_user_id=user_id(ACCOUNTANT),
                scope=DelegationScope.ALL,
                reason_code=DelegationReason.OTHER,
                starts_at=DEMO_UTC - timedelta(days=1),
                ends_at=DEMO_UTC + timedelta(days=7),
                created_by_user_id=user_id(OWNER),
                now=DEMO_UTC - timedelta(days=1),
            )
        )
    auth = service(seeded.engine)

    for permission in ("absence.read_medical", "dossier.download", "document.read"):
        with pytest.raises(AuthorizationDenied):
            auth.require(user_id(ACCOUNTANT), permission)


def test_accountant_role_cannot_be_widened_by_the_admin_matrix(seeded: MigratedDb) -> None:
    with Session(seeded.engine) as session, session.begin():  # type: ignore[arg-type]
        repository = SqlRoleRepository(session)
        role = repository.get_by_code(ORG_ID, "accountant")
        assert role is not None
        loaded = role.version
        role.grant_permission("absence.read_medical", now=DEMO)
        repository.save(role, expected_version=loaded)

    with pytest.raises(AuthorizationDenied):
        service(seeded.engine).require(user_id(ACCOUNTANT), "absence.read_medical")
