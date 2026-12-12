"""Audit chain and event store against PostgreSQL."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest
from sqlalchemy import Engine, func, select, text, update
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from staffloop.domain.platform.audit import AuditRecord
from staffloop.domain.shared.events import DomainEvent
from staffloop.infrastructure.audit.sql import SqlAuditLog
from staffloop.infrastructure.db.tables.platform import audit_logs, events
from staffloop.infrastructure.events.sql import SqlEventLog
from tests.integration.support import MigratedDb

pytestmark = pytest.mark.integration

ORG = UUID("10000000-0000-4000-8000-000000000010")
PERSON = UUID("10000000-0000-4000-8000-000000000011")
ACTOR = UUID("10000000-0000-4000-8000-000000000012")
NOW = datetime(2026, 1, 5, 9, 30, tzinfo=UTC)


def seed_organization(engine: Engine, organization_id: UUID = ORG) -> None:
    with engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO organizations "
                "(id, code, name, legal_name, country_code) "
                "VALUES (:id, :code, 'StaffLoop', 'StaffLoop SRL', 'MD')"
            ),
            {"id": organization_id, "code": f"ORG-{organization_id.hex[:6]}"},
        )
        connection.execute(
            text(
                "INSERT INTO people (id, organization_id, first_name, last_name, email) "
                "VALUES (:person, :org, 'Test', 'Actor', :email)"
            ),
            {
                "person": PERSON,
                "org": organization_id,
                "email": f"actor-{organization_id.hex[:6]}@example.test",
            },
        )
        connection.execute(
            text(
                "INSERT INTO users (id, organization_id, person_id, status) "
                "VALUES (:actor, :org, :person, 'active')"
            ),
            {"actor": ACTOR, "org": organization_id, "person": PERSON},
        )


def record(action: str = "request.submit") -> AuditRecord:
    return AuditRecord(
        organization_id=ORG,
        action=action,
        entity_type="request",
        actor_type="user",
        occurred_at=NOW,
        entity_id=uuid4(),
        actor_user_id=ACTOR,
        after_state={"status": "submitted"},
        trace_id="trace-1",
    )


def test_append_links_entries_and_verifies(migrated_db: MigratedDb) -> None:
    seed_organization(migrated_db.engine)
    with Session(migrated_db.engine) as session, session.begin():
        log = SqlAuditLog(session)
        first = log.append(record("request.submit"))
        second = log.append(record("request.approve"))

    assert first.chain_seq == 1
    assert second.chain_seq == 2
    assert second.prev_hash == first.entry_hash

    with Session(migrated_db.engine) as session:
        result = SqlAuditLog(session).verify()
    assert result.ok
    assert result.checked == 2


def test_tampering_with_a_stored_entry_breaks_the_chain(migrated_db: MigratedDb) -> None:
    seed_organization(migrated_db.engine)
    with Session(migrated_db.engine) as session, session.begin():
        log = SqlAuditLog(session)
        log.append(record("request.submit"))
        log.append(record("request.approve"))

    with migrated_db.engine.begin() as connection:
        connection.execute(
            text("ALTER TABLE audit_logs DISABLE TRIGGER trg_audit_logs_append_only")
        )
        connection.execute(
            update(audit_logs)
            .where(audit_logs.c.chain_seq == 2)
            .values(after_state={"status": "approved"})
        )
        connection.execute(text("ALTER TABLE audit_logs ENABLE TRIGGER trg_audit_logs_append_only"))

    with Session(migrated_db.engine) as session:
        result = SqlAuditLog(session).verify()
    assert not result.ok
    assert result.first_broken_seq == 2
    assert result.reason == "chain.entry_hash_mismatch"


def test_audit_rows_are_append_only(migrated_db: MigratedDb) -> None:
    seed_organization(migrated_db.engine)
    with Session(migrated_db.engine) as session, session.begin():
        SqlAuditLog(session).append(record())

    with pytest.raises(DBAPIError, match="append-only"), migrated_db.engine.begin() as connection:
        connection.execute(update(audit_logs).values(after_state={"tampered": True}))


def test_event_log_persists_the_envelope(migrated_db: MigratedDb) -> None:
    seed_organization(migrated_db.engine)
    event = DomainEvent(
        event_id=uuid4(),
        event_type="employee.hired",
        event_version=1,
        occurred_at=NOW,
        aggregate_type="employee",
        aggregate_id=uuid4(),
        aggregate_version=1,
        actor_type="user",
        actor_id=ACTOR,
        trace_id="trace-1",
    )
    with Session(migrated_db.engine) as session, session.begin():
        SqlEventLog(session).append(event, organization_id=ORG)

    with Session(migrated_db.engine) as session:
        stored = session.execute(
            select(events.c.event_type, events.c.payload, events.c.actor_type)
        ).one()
        assert session.execute(select(func.count()).select_from(events)).scalar_one() == 1
    assert stored.event_type == "employee.hired"
    assert stored.actor_type == "user"


def test_audit_actor_context_and_delegation_round_trip(migrated_db: MigratedDb) -> None:
    seed_organization(migrated_db.engine)
    delegation_id = uuid4()
    delegate = UUID("10000000-0000-4000-8000-0000000000de")
    with migrated_db.engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO people (id, organization_id, first_name, last_name) "
                "VALUES (:person, :org, 'Delegate', 'User')"
            ),
            {"person": delegate, "org": ORG},
        )
        connection.execute(
            text(
                "INSERT INTO users (id, organization_id, person_id, status) "
                "VALUES (:user, :org, :person, 'active')"
            ),
            {"user": delegate, "org": ORG, "person": delegate},
        )
        connection.execute(
            text(
                "INSERT INTO delegation_rules "
                "(id, organization_id, delegator_user_id, delegate_user_id, scope, "
                " reason_code, starts_at, ends_at, is_active, created_by_user_id) "
                "VALUES (:id, :org, :actor, :delegate, 'all', 'other', :start, :end, true, :actor)"
            ),
            {
                "id": delegation_id,
                "org": ORG,
                "actor": ACTOR,
                "delegate": delegate,
                "start": NOW,
                "end": datetime(2027, 1, 5, 9, 30, tzinfo=UTC),
            },
        )
    record = AuditRecord(
        organization_id=ORG,
        action="request.decide",
        entity_type="request",
        actor_type="user",
        occurred_at=NOW,
        entity_id=uuid4(),
        actor_user_id=ACTOR,
        actor_role="director",
        on_behalf_of_user_id=ACTOR,
        delegation_id=delegation_id,
        outcome="denied",
        error_code="sod_self_approval",
        request_id="req-audit-0001",
    )
    with Session(migrated_db.engine) as session, session.begin():
        SqlAuditLog(session).append(record)

    with Session(migrated_db.engine) as session:
        entries = SqlAuditLog(session).read_all()
        verification = SqlAuditLog(session).verify()
    assert len(entries) == 1
    stored = entries[0].record
    assert stored.actor_role == "director"
    assert stored.on_behalf_of_user_id == ACTOR
    assert stored.delegation_id == delegation_id
    assert stored.outcome == "denied"
    assert stored.error_code == "sod_self_approval"
    assert stored.request_id == "req-audit-0001"
    payload = stored.hash_payload()
    assert payload["actor"]["role"] == "director"
    assert payload["actor"]["delegation_id"] == str(delegation_id)
    assert payload["outcome"] == "denied"
    assert payload["error_code"] == "sod_self_approval"
    assert verification.ok
