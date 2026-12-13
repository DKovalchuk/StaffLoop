"""AC-06 HR-disabled anchor: offboarding completes through the delegation."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import text

from staffloop.application.offboarding import (
    CompleteOffboardingTask,
    ListOffboardingCases,
    ProcessOffboarding,
)
from staffloop.bootstrap.seed.personas import user_id
from staffloop.core.clock import FixedClock
from staffloop.infrastructure.db.uow import SqlUnitOfWorkFactory
from tests.integration.support import MigratedDb

pytestmark = pytest.mark.acceptance

LOCAL = ZoneInfo("Europe/Chisinau")
NOW = datetime(2026, 6, 15, 9, 0, tzinfo=LOCAL)
LWD = datetime(2026, 6, 22, 18, 0, tzinfo=LOCAL)
HR = 2
DIRECTOR = 1
MANAGER = 4
ACCOUNTANT = 12
ADMIN = 3
SEEDED_EMPLOYEE = 9
DELEGATION_ID = UUID("11000000-0000-4000-8000-000000000001")


def _hash(seed: str) -> str:
    import hashlib

    return hashlib.sha256(seed.encode("utf-8")).hexdigest()


def _case(seeded: MigratedDb) -> tuple[UUID, dict[str, dict[str, object]]]:
    employee_id = _employee_id(seeded, SEEDED_EMPLOYEE)
    factory = SqlUnitOfWorkFactory(seeded.engine)
    with factory() as uow:
        case = uow.offboarding.active_for_employee(employee_id)
        assert case is not None
        return case.id, {
            task.task_type.value: {"id": task.id, "version": task.version} for task in case.tasks
        }


def _employee_id(seeded: MigratedDb, index: int) -> UUID:
    with seeded.engine.connect() as connection:
        return connection.execute(
            text(
                "SELECT id FROM employees WHERE person_id = "
                "(SELECT person_id FROM users WHERE id = :user)"
            ),
            {"user": user_id(index)},
        ).scalar_one()


def _complete(
    seeded: MigratedDb,
    *,
    case_id: UUID,
    task: dict[str, object],
    actor_index: int,
    key: str,
) -> dict[str, object]:
    factory = SqlUnitOfWorkFactory(seeded.engine)
    result = CompleteOffboardingTask(factory, clock=FixedClock(NOW)).execute(
        actor_user_id=user_id(actor_index),
        case_id=case_id,
        task_id=task["id"],  # type: ignore[arg-type]
        evidence_kind="note",
        evidence_note="completed while HR is disabled",
        evidence_document_id=None,
        expected_version=task["version"],  # type: ignore[arg-type]
        idempotency_key=key,
        request_hash=_hash(key),
        method="POST",
        path=f"/api/v1/hr/offboarding/{case_id}/tasks/{task['id']}/complete",
    )
    return dict(result.body)


def test_ac06_hr_is_disabled_and_the_director_sees_the_delegated_case(
    seeded: MigratedDb,
) -> None:
    with seeded.engine.connect() as connection:
        hr = connection.execute(
            text("SELECT status FROM users WHERE id = :id"), {"id": user_id(HR)}
        ).scalar_one()
        pending_to_hr = connection.execute(
            text(
                "SELECT count(*) FROM requests WHERE current_approver_user_id = :hr "
                "AND status IN ('submitted','pending_manager','pending_director','needs_doc')"
            ),
            {"hr": user_id(HR)},
        ).scalar_one()
    assert hr == "disabled"
    assert pending_to_hr == 0

    listing = ListOffboardingCases(
        SqlUnitOfWorkFactory(seeded.engine), clock=FixedClock(NOW)
    ).execute(
        actor_user_id=user_id(DIRECTOR),
        status=None,
        employee_id=None,
        page=1,
        page_size=20,
    )
    assert listing["meta"]["total"] >= 1  # type: ignore[index]
    items = listing["items"]
    assert isinstance(items, list)
    assert {item["status"] for item in items if isinstance(item, dict)} == {"notice_running"}


def test_ac06_offboarding_completes_and_the_audit_records_the_delegation(
    seeded: MigratedDb,
) -> None:
    case_id, tasks = _case(seeded)
    access = _complete(
        seeded,
        case_id=case_id,
        task=tasks["access_revocation"],
        actor_index=DIRECTOR,
        key="ac06-access-0001",
    )
    assert access["offboarding_case"]["status"] == "handover"

    with seeded.engine.connect() as connection:
        audit = connection.execute(
            text(
                "SELECT actor_user_id, delegation_id, on_behalf_of_user_id FROM audit_logs "
                "WHERE action = 'offboarding.task.complete' "
                "AND entity_id = :task ORDER BY chain_seq DESC LIMIT 1"
            ),
            {"task": tasks["access_revocation"]["id"]},
        ).one()
    assert audit.actor_user_id == user_id(DIRECTOR)
    assert audit.delegation_id == DELEGATION_ID
    assert audit.on_behalf_of_user_id == user_id(HR)

    for task_type, actor, key in (
        ("handover", MANAGER, "ac06-handover-0001"),
        ("exit_interview", DIRECTOR, "ac06-exit-0001"),
        ("payroll", ACCOUNTANT, "ac06-payroll-0001"),
        ("asset_return", ADMIN, "ac06-asset-0001"),
    ):
        _complete(
            seeded,
            case_id=case_id,
            task=tasks[task_type],
            actor_index=actor,
            key=key,
        )

    report = ProcessOffboarding(
        SqlUnitOfWorkFactory(seeded.engine), clock=FixedClock(LWD)
    ).execute()
    assert report["terminated"] == 1

    with seeded.engine.connect() as connection:
        case_status = connection.execute(
            text("SELECT status FROM offboarding_cases WHERE id = :id"), {"id": case_id}
        ).scalar_one()
        employee_status = connection.execute(
            text(
                "SELECT status FROM employees WHERE person_id = "
                "(SELECT person_id FROM users WHERE id = :user)"
            ),
            {"user": user_id(SEEDED_EMPLOYEE)},
        ).scalar_one()
        director_audit = connection.execute(
            text(
                "SELECT delegation_id, on_behalf_of_user_id FROM audit_logs "
                "WHERE action = 'offboarding.task.complete' AND actor_user_id = :director "
                "ORDER BY chain_seq DESC LIMIT 1"
            ),
            {"director": user_id(DIRECTOR)},
        ).one()
        orphaned = connection.execute(
            text(
                "SELECT count(*) FROM requests WHERE current_approver_user_id = :hr "
                "AND status IN ('submitted','pending_manager','pending_director','needs_doc')"
            ),
            {"hr": user_id(HR)},
        ).scalar_one()
    assert case_status == "terminated"
    assert employee_status == "terminated"
    assert director_audit.delegation_id == DELEGATION_ID
    assert director_audit.on_behalf_of_user_id == user_id(HR)
    assert orphaned == 0
