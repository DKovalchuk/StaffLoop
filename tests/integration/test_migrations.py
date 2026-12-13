"""Initial migration creates the canonical schema and drops it cleanly."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from staffloop.domain.platform.audit import GENESIS_PREV_HASH
from staffloop.infrastructure.audit.sql import SqlAuditLog
from tests.integration.support import ROOT, MigratedDb, database_url

pytestmark = pytest.mark.integration

CANONICAL_TABLE_COUNT = 60


def test_single_head() -> None:
    script = ScriptDirectory.from_config(Config(str(ROOT / "alembic.ini")))
    assert script.get_heads() == ["0008"]


def test_upgrade_creates_every_canonical_table(migrated_db: MigratedDb) -> None:
    with migrated_db.engine.connect() as connection:
        tables = connection.execute(
            text("SELECT table_name FROM information_schema.tables WHERE table_schema = :schema"),
            {"schema": migrated_db.schema},
        ).scalars()
        names = set(tables)
        version = connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
        triggers = connection.execute(
            text(
                "SELECT count(*) FROM pg_trigger t "
                "JOIN pg_class c ON c.oid = t.tgrelid "
                "JOIN pg_namespace n ON n.oid = c.relnamespace "
                "WHERE NOT t.tgisinternal AND n.nspname = :schema"
            ),
            {"schema": migrated_db.schema},
        ).scalar_one()

    assert version == "0008"
    assert len(names - {"alembic_version"}) == CANONICAL_TABLE_COUNT
    assert {"organizations", "employees", "audit_logs", "outbox_events"} <= names
    assert triggers == 3
    with migrated_db.engine.connect() as connection:
        audit_columns = set(
            connection.execute(
                text(
                    "SELECT column_name FROM information_schema.columns "
                    "WHERE table_schema = :schema AND table_name = 'audit_logs'"
                ),
                {"schema": migrated_db.schema},
            ).scalars()
        )
    assert {
        "actor_role",
        "on_behalf_of_user_id",
        "delegation_id",
        "outcome",
        "error_code",
        "correlation_id",
    } <= (audit_columns)
    with migrated_db.engine.connect() as connection:
        requisition_columns = set(
            connection.execute(
                text(
                    "SELECT column_name FROM information_schema.columns "
                    "WHERE table_schema = :schema AND table_name = 'requisitions'"
                ),
                {"schema": migrated_db.schema},
            ).scalars()
        )
        offer_columns = set(
            connection.execute(
                text(
                    "SELECT column_name FROM information_schema.columns "
                    "WHERE table_schema = :schema AND table_name = 'offers'"
                ),
                {"schema": migrated_db.schema},
            ).scalars()
        )
    assert "target_start_date" in requisition_columns
    assert {"end_date", "work_schedule_id"} <= offer_columns
    with migrated_db.engine.connect() as connection:
        offboarding_columns = set(
            connection.execute(
                text(
                    "SELECT column_name FROM information_schema.columns "
                    "WHERE table_schema = :schema AND table_name = 'offboarding_cases'"
                ),
                {"schema": migrated_db.schema},
            ).scalars()
        )
    assert "cancelled_at" in offboarding_columns
    with migrated_db.engine.connect() as connection:
        token_index = connection.execute(
            text(
                "SELECT indexname FROM pg_indexes WHERE schemaname = :schema "
                "AND indexname = 'uq_offers_token_hash'"
            ),
            {"schema": migrated_db.schema},
        ).scalar_one_or_none()
    assert token_index == "uq_offers_token_hash"


def test_downgrade_removes_the_schema() -> None:
    admin = create_engine(database_url(), isolation_level="AUTOCOMMIT")
    schema = f"t_{uuid4().hex[:12]}"
    with admin.connect() as connection:
        connection.execute(text(f'CREATE SCHEMA "{schema}"'))
    url = make_url(database_url()).set(query={"options": f"-csearch_path={schema}"})
    engine = create_engine(url)
    try:
        with engine.connect() as connection:
            config = Config(str(ROOT / "alembic.ini"))
            config.attributes["connection"] = connection
            command.upgrade(config, "head")
            connection.commit()
        with engine.connect() as connection:
            config = Config(str(ROOT / "alembic.ini"))
            config.attributes["connection"] = connection
            command.downgrade(config, "base")
            connection.commit()
        with engine.connect() as connection:
            remaining = set(
                connection.execute(
                    text(
                        "SELECT table_name FROM information_schema.tables "
                        "WHERE table_schema = :schema"
                    ),
                    {"schema": schema},
                ).scalars()
            )
        assert remaining == {"alembic_version"}
    finally:
        engine.dispose()
        with admin.connect() as connection:
            connection.execute(text(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE'))
        admin.dispose()


def test_v2_identity_and_reference_shape(migrated_db: MigratedDb) -> None:
    with migrated_db.engine.connect() as connection:
        user_columns = set(
            connection.execute(
                text(
                    "SELECT column_name FROM information_schema.columns "
                    "WHERE table_schema = :schema AND table_name = 'users'"
                ),
                {"schema": migrated_db.schema},
            ).scalars()
        )
        check_names = set(
            connection.execute(
                text(
                    "SELECT conname FROM pg_constraint c "
                    "JOIN pg_class t ON t.oid = c.conrelid "
                    "JOIN pg_namespace n ON n.oid = t.relnamespace "
                    "WHERE n.nspname = :schema AND c.contype = 'c'"
                ),
                {"schema": migrated_db.schema},
            ).scalars()
        )
        locale_count = connection.execute(text("SELECT count(*) FROM locales")).scalar_one()
        pay_codes = connection.execute(text("SELECT count(*) FROM pay_codes")).scalar_one()
        token_columns = set(
            connection.execute(
                text(
                    "SELECT column_name FROM information_schema.columns "
                    "WHERE table_schema = :schema AND table_name = 'agent_tokens'"
                ),
                {"schema": migrated_db.schema},
            ).scalars()
        )

    assert {"status", "preferred_locale", "is_demo", "is_active"} <= user_columns
    assert not {"email", "password_hash", "role"} & user_columns
    assert "ck_requests_status" not in check_names
    assert "ck_absence_types_code" not in check_names
    assert "scopes" in token_columns
    assert locale_count == 3
    assert pay_codes == 9

    with migrated_db.engine.connect() as connection:
        head_tables = set(
            connection.execute(
                text(
                    "SELECT table_name FROM information_schema.tables WHERE table_schema = :schema"
                ),
                {"schema": migrated_db.schema},
            ).scalars()
        )
    assert "agent_confirm_tokens" in head_tables
    assert "agent_token_scopes" not in head_tables


def test_v3_coverage_requirement_scope_columns(migrated_db: MigratedDb) -> None:
    with migrated_db.engine.connect() as connection:
        columns = {
            row.column_name: row
            for row in connection.execute(
                text(
                    "SELECT column_name, is_nullable, column_default "
                    "FROM information_schema.columns "
                    "WHERE table_schema = :schema AND table_name = 'coverage_requirements'"
                ),
                {"schema": migrated_db.schema},
            ).mappings()
        }

    assert {"applies_on", "days_of_week", "includes_holidays"} <= set(columns)
    assert columns["applies_on"].is_nullable == "NO"
    assert columns["days_of_week"].is_nullable == "YES"
    assert columns["includes_holidays"].is_nullable == "NO"
    assert "'working_days'" in (columns["applies_on"].column_default or "")
    assert "false" in (columns["includes_holidays"].column_default or "")


def test_v3_upgrades_a_v2_database_with_existing_coverage_rows() -> None:
    admin = create_engine(database_url(), isolation_level="AUTOCOMMIT")
    schema = f"t_{uuid4().hex[:12]}"
    with admin.connect() as connection:
        connection.execute(text(f'CREATE SCHEMA "{schema}"'))
    url = make_url(database_url()).set(query={"options": f"-csearch_path={schema}"})
    engine = create_engine(url)
    organization_id = uuid4()
    org_unit_id = uuid4()
    requirement_id = uuid4()
    try:
        with engine.connect() as connection:
            config = Config(str(ROOT / "alembic.ini"))
            config.attributes["connection"] = connection
            command.upgrade(config, "0002")
            connection.commit()
        with engine.connect() as connection:
            connection.execute(
                text(
                    "INSERT INTO organizations "
                    "(id, code, name, legal_name, country_code) "
                    "VALUES (:id, 'ORG-TEST', 'Test', 'Test SRL', 'MD')"
                ),
                {"id": organization_id},
            )
            connection.execute(
                text(
                    "INSERT INTO org_units "
                    "(id, organization_id, code, name, unit_type, path) "
                    "VALUES (:id, :organization_id, 'UNIT-TEST', 'Test', 'department', :path)"
                ),
                {
                    "id": org_unit_id,
                    "organization_id": organization_id,
                    "path": f"/{organization_id}/",
                },
            )
            connection.execute(
                text(
                    "INSERT INTO coverage_requirements "
                    "(id, organization_id, org_unit_id, code, name, scope, severity, "
                    "effective_from) "
                    "VALUES (:id, :organization_id, :org_unit_id, 'COV-TEST', 'Test', "
                    "'org_unit', 'hard', '2026-01-01')"
                ),
                {
                    "id": requirement_id,
                    "organization_id": organization_id,
                    "org_unit_id": org_unit_id,
                },
            )
            connection.commit()
        with engine.connect() as connection:
            config = Config(str(ROOT / "alembic.ini"))
            config.attributes["connection"] = connection
            command.upgrade(config, "head")
            connection.commit()
        with engine.connect() as connection:
            row = (
                connection.execute(
                    text(
                        "SELECT applies_on, days_of_week, includes_holidays "
                        "FROM coverage_requirements WHERE id = :id"
                    ),
                    {"id": requirement_id},
                )
                .mappings()
                .one()
            )
        assert row["applies_on"] == "working_days"
        assert row["days_of_week"] is None
        assert row["includes_holidays"] is False
    finally:
        engine.dispose()
        with admin.connect() as connection:
            connection.execute(text(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE'))
        admin.dispose()


def test_0004_keeps_a_pre_t03_audit_chain_verifiable() -> None:
    """Upgrade from 0002: the old canonical payload still verifies after the new columns."""
    admin = create_engine(database_url(), isolation_level="AUTOCOMMIT")
    schema = f"t_{uuid4().hex[:12]}"
    with admin.connect() as connection:
        connection.execute(text(f'CREATE SCHEMA "{schema}"'))
    url = make_url(database_url()).set(query={"options": f"-csearch_path={schema}"})
    engine = create_engine(url)
    org = UUID("00000000-0000-4000-8000-0000000000a1")
    person = UUID("00000000-0000-4000-8000-0000000000a2")
    actor = UUID("00000000-0000-4000-8000-0000000000a3")
    entity = UUID("00000000-0000-4000-8000-0000000000a4")
    # Exact canonical payload and hash produced by the pre-T03 AuditRecord for this row.
    legacy_payload = (
        '{"action":"request.submit","actor":{"agent_token_id":null,"type":"user",'
        '"user_id":"00000000-0000-4000-8000-0000000000a3"},"after_state":null,'
        '"before_state":null,"entity":{"id":"00000000-0000-4000-8000-0000000000a4",'
        '"type":"request"},"occurred_at":"2026-01-05T09:30:00.000000+00:00",'
        '"organization_id":"00000000-0000-4000-8000-0000000000a1","request_id":null,'
        '"trace_id":null}'
    )
    legacy_hash = "ac1e18e2b28f86a73ba52def387473101c09794dd211be30acabcbe9521b38d2"
    try:
        with engine.connect() as connection:
            config = Config(str(ROOT / "alembic.ini"))
            config.attributes["connection"] = connection
            command.upgrade(config, "0002")
            connection.commit()
        with engine.begin() as connection:
            connection.execute(
                text(
                    "INSERT INTO organizations "
                    "(id, code, name, legal_name, country_code) "
                    "VALUES (:id, 'ORG-MIG', 'StaffLoop', 'StaffLoop SRL', 'MD')"
                ),
                {"id": org},
            )
            connection.execute(
                text(
                    "INSERT INTO people (id, organization_id, first_name, last_name) "
                    "VALUES (:id, :org, 'Test', 'Actor')"
                ),
                {"id": person, "org": org},
            )
            connection.execute(
                text(
                    "INSERT INTO users (id, organization_id, person_id, status) "
                    "VALUES (:id, :org, :person, 'active')"
                ),
                {"id": actor, "org": org, "person": person},
            )
            connection.execute(
                text(
                    "INSERT INTO audit_logs "
                    "(organization_id, actor_user_id, actor_type, action, entity_type, entity_id, "
                    " hash_payload, prev_hash, entry_hash, occurred_at) "
                    "VALUES (:org, :actor, 'user', :action, :entity, :entity_id, "
                    " CAST(:payload AS jsonb), :prev, :entry, :at)"
                ),
                {
                    "org": org,
                    "actor": actor,
                    "action": "request.submit",
                    "entity": "request",
                    "entity_id": entity,
                    "payload": legacy_payload,
                    "prev": GENESIS_PREV_HASH,
                    "entry": legacy_hash,
                    "at": datetime(2026, 1, 5, 9, 30, tzinfo=UTC),
                },
            )
        with engine.connect() as connection:
            config = Config(str(ROOT / "alembic.ini"))
            config.attributes["connection"] = connection
            command.upgrade(config, "head")
            connection.commit()
        with engine.begin() as connection:
            outcome = connection.execute(text("SELECT outcome FROM audit_logs")).scalar_one()
        with Session(engine) as session:
            verification = SqlAuditLog(session).verify()
        assert outcome == "success"
        assert verification.ok
    finally:
        engine.dispose()
        with admin.connect() as connection:
            connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        admin.dispose()


def test_0004_downgrade_succeeds_after_t03_role_events() -> None:
    """Rollback is safe once the new aggregate types have been written."""
    admin = create_engine(database_url(), isolation_level="AUTOCOMMIT")
    schema = f"t_{uuid4().hex[:12]}"
    with admin.connect() as connection:
        connection.execute(text(f'CREATE SCHEMA "{schema}"'))
    url = make_url(database_url()).set(query={"options": f"-csearch_path={schema}"})
    engine = create_engine(url)
    org = UUID("00000000-0000-4000-8000-0000000000b1")
    person = UUID("00000000-0000-4000-8000-0000000000b2")
    user = UUID("00000000-0000-4000-8000-0000000000b3")
    try:
        with engine.connect() as connection:
            config = Config(str(ROOT / "alembic.ini"))
            config.attributes["connection"] = connection
            command.upgrade(config, "head")
            connection.commit()
        with engine.begin() as connection:
            connection.execute(
                text(
                    "INSERT INTO organizations "
                    "(id, code, name, legal_name, country_code) "
                    "VALUES (:id, 'ORG-ROLLBACK', 'StaffLoop', 'StaffLoop SRL', 'MD')"
                ),
                {"id": org},
            )
            connection.execute(
                text(
                    "INSERT INTO people (id, organization_id, first_name, last_name) "
                    "VALUES (:id, :org, 'Test', 'Actor')"
                ),
                {"id": person, "org": org},
            )
            connection.execute(
                text(
                    "INSERT INTO users (id, organization_id, person_id, status) "
                    "VALUES (:id, :org, :person, 'active')"
                ),
                {"id": user, "org": org, "person": person},
            )
            connection.execute(
                text(
                    "INSERT INTO events "
                    "(organization_id, event_type, aggregate_type, aggregate_id, actor_type, "
                    " occurred_at) "
                    "VALUES (:org, 'role.updated', 'role', :role, 'system', now())"
                ),
                {"org": org, "role": user},
            )
        with engine.connect() as connection:
            config = Config(str(ROOT / "alembic.ini"))
            config.attributes["connection"] = connection
            command.downgrade(config, "0003")
            connection.commit()
        with engine.connect() as connection:
            version = connection.execute(
                text("SELECT version_num FROM alembic_version")
            ).scalar_one()
            columns = set(
                connection.execute(
                    text(
                        "SELECT column_name FROM information_schema.columns "
                        "WHERE table_schema = :schema AND table_name = 'audit_logs'"
                    ),
                    {"schema": schema},
                ).scalars()
            )
            events = connection.execute(text("SELECT count(*) FROM events")).scalar_one()
        assert version == "0003"
        assert "outcome" not in columns
        assert events == 1
    finally:
        engine.dispose()
        with admin.connect() as connection:
            connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        admin.dispose()


def test_v8_export_tokens_shape(migrated_db: MigratedDb) -> None:
    with migrated_db.engine.connect() as connection:
        columns = {
            row.column_name: row
            for row in connection.execute(
                text(
                    "SELECT column_name, is_nullable FROM information_schema.columns "
                    "WHERE table_schema = :schema AND table_name = 'export_tokens'"
                ),
                {"schema": migrated_db.schema},
            ).mappings()
        }
        constraints = set(
            connection.execute(
                text(
                    "SELECT conname FROM pg_constraint c "
                    "JOIN pg_class t ON t.oid = c.conrelid "
                    "JOIN pg_namespace n ON n.oid = t.relnamespace "
                    "WHERE n.nspname = :schema AND t.relname = 'export_tokens'"
                ),
                {"schema": migrated_db.schema},
            ).scalars()
        )
        indexes = set(
            connection.execute(
                text(
                    "SELECT indexname FROM pg_indexes "
                    "WHERE schemaname = :schema AND tablename = 'export_tokens'"
                ),
                {"schema": migrated_db.schema},
            ).scalars()
        )
        comment = connection.execute(
            text("SELECT obj_description(to_regclass(:table), 'pg_class')"),
            {"table": f"{migrated_db.schema}.export_tokens"},
        ).scalar_one()

    assert {
        "id",
        "organization_id",
        "agent_token_id",
        "user_id",
        "period_month",
        "export_kind",
        "token_hash",
        "expires_at",
        "consumed_at",
        "created_at",
        "version",
    } <= set(columns)
    assert columns["user_id"].is_nullable == "NO"
    assert columns["period_month"].is_nullable == "NO"
    assert columns["consumed_at"].is_nullable == "YES"
    assert {
        "uq_export_tokens_hash",
        "ck_export_tokens_hash",
        "ck_export_tokens_period",
        "ck_export_tokens_expiry",
    } <= constraints
    assert {"ix_export_tokens_expiry", "ix_export_tokens_token"} <= indexes
    assert comment is not None and "TTL 300 seconds" in comment


def test_0008_upgrades_a_0007_database_and_enforces_token_constraints() -> None:
    from sqlalchemy.exc import IntegrityError

    admin = create_engine(database_url(), isolation_level="AUTOCOMMIT")
    schema = f"t_{uuid4().hex[:12]}"
    with admin.connect() as connection:
        connection.execute(text(f'CREATE SCHEMA "{schema}"'))
    url = make_url(database_url()).set(query={"options": f"-csearch_path={schema}"})
    engine = create_engine(url)
    organization_id = uuid4()
    person_id = uuid4()
    user_id = uuid4()
    token_id = uuid4()
    try:
        with engine.connect() as connection:
            config = Config(str(ROOT / "alembic.ini"))
            config.attributes["connection"] = connection
            command.upgrade(config, "0007")
            connection.commit()
        with engine.begin() as connection:
            connection.execute(
                text(
                    "INSERT INTO organizations "
                    "(id, code, name, legal_name, country_code) "
                    "VALUES (:id, 'ORG-T21', 'T21', 'T21 SRL', 'MD')"
                ),
                {"id": organization_id},
            )
            connection.execute(
                text(
                    "INSERT INTO people (id, organization_id, first_name, last_name) "
                    "VALUES (:id, :org, 'Export', 'Owner')"
                ),
                {"id": person_id, "org": organization_id},
            )
            connection.execute(
                text(
                    "INSERT INTO users (id, organization_id, person_id, status) "
                    "VALUES (:id, :org, :person, 'active')"
                ),
                {"id": user_id, "org": organization_id, "person": person_id},
            )
        with engine.connect() as connection:
            config = Config(str(ROOT / "alembic.ini"))
            config.attributes["connection"] = connection
            command.upgrade(config, "head")
            connection.commit()
        with engine.begin() as connection:
            version = connection.execute(
                text("SELECT version_num FROM alembic_version")
            ).scalar_one()
            connection.execute(
                text(
                    "INSERT INTO export_tokens "
                    "(id, organization_id, user_id, period_month, export_kind, token_hash, "
                    " expires_at, created_at) "
                    "VALUES (:id, :org, :user, '2026-03-01', 'pontaj', :hash, "
                    "'2026-03-31T10:05:00Z', '2026-03-31T10:00:00Z')"
                ),
                {
                    "id": token_id,
                    "org": organization_id,
                    "user": user_id,
                    "hash": "a" * 64,
                },
            )
        assert version == "0008"
        with engine.connect() as connection:
            count = connection.execute(text("SELECT count(*) FROM export_tokens")).scalar_one()
        assert count == 1
        with pytest.raises(IntegrityError), engine.begin() as connection:
            connection.execute(
                text(
                    "INSERT INTO export_tokens "
                    "(id, organization_id, user_id, period_month, export_kind, token_hash, "
                    " expires_at, created_at) "
                    "VALUES (:id, :org, :user, '2026-03-01', 'pontaj', :hash, "
                    "'2026-03-31T10:05:00Z', '2026-03-31T10:00:00Z')"
                ),
                {
                    "id": token_id,
                    "org": organization_id,
                    "user": user_id,
                    "hash": "a" * 64,
                },
            )
        with pytest.raises(IntegrityError), engine.begin() as connection:
            connection.execute(
                text(
                    "INSERT INTO export_tokens "
                    "(id, organization_id, user_id, period_month, export_kind, token_hash, "
                    " expires_at, created_at) "
                    "VALUES (:id, :org, :user, '2026-03-02', 'pontaj', :hash, "
                    "'2026-03-31T10:05:00Z', '2026-03-31T10:00:00Z')"
                ),
                {
                    "id": uuid4(),
                    "org": organization_id,
                    "user": user_id,
                    "hash": "b" * 64,
                },
            )
    finally:
        engine.dispose()
        with admin.connect() as connection:
            connection.execute(text(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE'))
        admin.dispose()
