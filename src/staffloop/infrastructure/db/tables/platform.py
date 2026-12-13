"""SQLAlchemy table definitions for the platform tables used by T02.

Columns and constraints follow ``SPEC/11_DATA_MODEL.sql``. Foreign keys to tables that are
owned by later tasks are declared by name; the database, not the ORM, enforces them.
"""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from staffloop.infrastructure.db.base import Base

JSON = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")
INET = postgresql.INET()

events = sa.Table(
    "events",
    Base.metadata,
    sa.Column("id", sa.Uuid, primary_key=True, server_default=sa.text("gen_random_uuid()")),
    sa.Column("organization_id", sa.Uuid, sa.ForeignKey("organizations.id"), nullable=False),
    sa.Column("event_type", sa.Text, nullable=False),
    sa.Column("aggregate_type", sa.Text, nullable=False),
    sa.Column("aggregate_id", sa.Uuid, nullable=False),
    sa.Column("payload", JSON, nullable=False, server_default=sa.text("'{}'::jsonb")),
    sa.Column("actor_user_id", sa.Uuid, sa.ForeignKey("users.id"), nullable=True),
    sa.Column("actor_type", sa.Text, nullable=False, server_default=sa.text("'system'")),
    sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
    sa.Column(
        "recorded_at",
        sa.DateTime(timezone=True),
        nullable=False,
        server_default=sa.text("now()"),
    ),
    sa.Column("correlation_id", sa.Uuid, nullable=True),
    sa.Column("causation_id", sa.Uuid, nullable=True),
)

audit_logs = sa.Table(
    "audit_logs",
    Base.metadata,
    sa.Column("id", sa.Uuid, primary_key=True, server_default=sa.text("gen_random_uuid()")),
    sa.Column("organization_id", sa.Uuid, sa.ForeignKey("organizations.id"), nullable=False),
    sa.Column("chain_seq", sa.BigInteger, sa.Identity(always=False), nullable=False, unique=True),
    sa.Column("actor_user_id", sa.Uuid, sa.ForeignKey("users.id"), nullable=True),
    sa.Column("actor_type", sa.Text, nullable=False, server_default=sa.text("'system'")),
    sa.Column("actor_role", sa.Text, nullable=True),
    sa.Column(
        "on_behalf_of_user_id",
        sa.Uuid,
        sa.ForeignKey("users.id"),
        nullable=True,
    ),
    sa.Column(
        "delegation_id",
        sa.Uuid,
        sa.ForeignKey("delegation_rules.id"),
        nullable=True,
    ),
    sa.Column(
        "agent_token_id",
        sa.Uuid,
        sa.ForeignKey("agent_tokens.id"),
        nullable=True,
    ),
    sa.Column("action", sa.Text, nullable=False),
    sa.Column("entity_type", sa.Text, nullable=False),
    sa.Column("entity_id", sa.Uuid, nullable=True),
    sa.Column("before_state", JSON, nullable=True),
    sa.Column("after_state", JSON, nullable=True),
    sa.Column("outcome", sa.Text, nullable=False, server_default=sa.text("'success'")),
    sa.Column("error_code", sa.Text, nullable=True),
    sa.Column("hash_payload", JSON, nullable=False),
    sa.Column("prev_hash", sa.Text, nullable=False),
    sa.Column("entry_hash", sa.Text, nullable=False),
    sa.Column("hash_algo", sa.Text, nullable=False, server_default=sa.text("'sha256'")),
    sa.Column("request_id", sa.Text, nullable=True),
    sa.Column("correlation_id", sa.Uuid, nullable=True),
    sa.Column("trace_id", sa.Text, nullable=True),
    sa.Column("ip_address", INET, nullable=True),
    sa.Column("user_agent", sa.Text, nullable=True),
    sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
    sa.Column(
        "created_at",
        sa.DateTime(timezone=True),
        nullable=False,
        server_default=sa.text("now()"),
    ),
)

demo_state = sa.Table(
    "demo_state",
    Base.metadata,
    sa.Column("id", sa.Uuid, primary_key=True),
    sa.Column("organization_id", sa.Uuid, sa.ForeignKey("organizations.id"), nullable=False),
    sa.Column("timezone", sa.Text, nullable=False, server_default=sa.text("'Europe/Chisinau'")),
    sa.Column("clock_instant", sa.DateTime(timezone=True), nullable=False),
    sa.Column("clock_frozen", sa.Boolean, nullable=False, server_default=sa.text("true")),
    sa.Column("seed_version", sa.Text, nullable=False),
    sa.Column("anchor", JSON, nullable=False, server_default=sa.text("'{}'::jsonb")),
    sa.Column("ledger_seq", sa.BigInteger, nullable=False, server_default=sa.text("0")),
    sa.Column("reset_count", sa.Integer, nullable=False, server_default=sa.text("0")),
    sa.Column("last_reset_at", sa.DateTime(timezone=True), nullable=True),
    sa.Column(
        "created_at",
        sa.DateTime(timezone=True),
        nullable=False,
        server_default=sa.text("now()"),
    ),
    sa.Column(
        "updated_at",
        sa.DateTime(timezone=True),
        nullable=False,
        server_default=sa.text("now()"),
    ),
    sa.Column("version", sa.Integer, nullable=False, server_default=sa.text("0")),
)


idempotency_keys = sa.Table(
    "idempotency_keys",
    Base.metadata,
    sa.Column("id", sa.Uuid, primary_key=True, server_default=sa.text("gen_random_uuid()")),
    sa.Column("organization_id", sa.Uuid, sa.ForeignKey("organizations.id"), nullable=False),
    sa.Column("principal_type", sa.Text, nullable=False),
    sa.Column("principal_id", sa.Uuid, nullable=True),
    sa.Column("method", sa.Text, nullable=False),
    sa.Column("path", sa.Text, nullable=False),
    sa.Column("idempotency_key", sa.Text, nullable=False),
    sa.Column("request_hash", sa.Text, nullable=False),
    sa.Column("state", sa.Text, nullable=False, server_default=sa.text("'in_progress'")),
    sa.Column("response_status", sa.Integer, nullable=True),
    sa.Column("response_body", JSON, nullable=True),
    sa.Column("resource_id", sa.Uuid, nullable=True),
    sa.Column("locked_until", sa.DateTime(timezone=True), nullable=True),
    sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
    sa.Column(
        "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")
    ),
    sa.Column(
        "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")
    ),
    sa.Column("version", sa.Integer, nullable=False, server_default=sa.text("0")),
)

outbox_events = sa.Table(
    "outbox_events",
    Base.metadata,
    sa.Column("id", sa.Uuid, primary_key=True),
    sa.Column("organization_id", sa.Uuid, sa.ForeignKey("organizations.id"), nullable=False),
    sa.Column("event_id", sa.Uuid, sa.ForeignKey("events.id"), nullable=True, unique=True),
    sa.Column("aggregate_type", sa.Text, nullable=False),
    sa.Column("aggregate_id", sa.Uuid, nullable=False),
    sa.Column("event_type", sa.Text, nullable=False),
    sa.Column("payload", JSON, nullable=False, server_default=sa.text("'{}'::jsonb")),
    sa.Column("headers", JSON, nullable=False, server_default=sa.text("'{}'::jsonb")),
    sa.Column("status", sa.Text, nullable=False, server_default=sa.text("'pending'")),
    sa.Column("available_at", sa.DateTime(timezone=True), nullable=False),
    sa.Column("attempts", sa.Integer, nullable=False, server_default=sa.text("0")),
    sa.Column("max_attempts", sa.Integer, nullable=False, server_default=sa.text("5")),
    sa.Column("locked_by", sa.Text, nullable=True),
    sa.Column("locked_at", sa.DateTime(timezone=True), nullable=True),
    sa.Column("last_error", sa.Text, nullable=True),
    sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
    sa.Column(
        "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")
    ),
    sa.Column(
        "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")
    ),
    sa.Column("version", sa.Integer, nullable=False, server_default=sa.text("0")),
)

dead_letter_events = sa.Table(
    "dead_letter_events",
    Base.metadata,
    sa.Column("id", sa.Uuid, primary_key=True),
    sa.Column("organization_id", sa.Uuid, sa.ForeignKey("organizations.id"), nullable=False),
    sa.Column(
        "outbox_event_id",
        sa.Uuid,
        sa.ForeignKey("outbox_events.id"),
        nullable=False,
        unique=True,
    ),
    sa.Column("event_type", sa.Text, nullable=False),
    sa.Column("payload", JSON, nullable=False, server_default=sa.text("'{}'::jsonb")),
    sa.Column("error_code", sa.Text, nullable=False),
    sa.Column("error_message", sa.Text, nullable=False),
    sa.Column("attempts", sa.Integer, nullable=False),
    sa.Column("failed_at", sa.DateTime(timezone=True), nullable=False),
    sa.Column("requeued_at", sa.DateTime(timezone=True), nullable=True),
    sa.Column("requeued_by_user_id", sa.Uuid, nullable=True),
    sa.Column(
        "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")
    ),
    sa.Column(
        "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")
    ),
    sa.Column("version", sa.Integer, nullable=False, server_default=sa.text("0")),
)


agent_confirm_tokens = sa.Table(
    "agent_confirm_tokens",
    Base.metadata,
    sa.Column("id", sa.Uuid, primary_key=True, server_default=sa.text("gen_random_uuid()")),
    sa.Column("organization_id", sa.Uuid, sa.ForeignKey("organizations.id"), nullable=False),
    sa.Column("agent_token_id", sa.Uuid, sa.ForeignKey("agent_tokens.id"), nullable=True),
    sa.Column("offer_token_hash", sa.Text, nullable=True),
    sa.Column("tool", sa.Text, nullable=False),
    sa.Column("subject_user_id", sa.Uuid, sa.ForeignKey("users.id"), nullable=True),
    sa.Column("token_hash", sa.Text, nullable=False),
    sa.Column("arguments_hash", sa.Text, nullable=False),
    sa.Column("preview_hash", sa.Text, nullable=False),
    sa.Column("facts_hash", sa.Text, nullable=True),
    sa.Column("correlation_id", sa.Uuid, nullable=True),
    sa.Column("consumed_at", sa.DateTime(timezone=True), nullable=True),
    sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
    sa.Column(
        "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")
    ),
    sa.Column("version", sa.Integer, nullable=False, server_default=sa.text("0")),
)


export_tokens = sa.Table(
    "export_tokens",
    Base.metadata,
    sa.Column("id", sa.Uuid, primary_key=True, server_default=sa.text("gen_random_uuid()")),
    sa.Column("organization_id", sa.Uuid, sa.ForeignKey("organizations.id"), nullable=False),
    sa.Column("agent_token_id", sa.Uuid, sa.ForeignKey("agent_tokens.id"), nullable=True),
    sa.Column("user_id", sa.Uuid, sa.ForeignKey("users.id"), nullable=False),
    sa.Column("period_month", sa.Date, nullable=False),
    sa.Column("export_kind", sa.Text, sa.ForeignKey("export_kinds.code"), nullable=False),
    sa.Column("token_hash", sa.Text, nullable=False),
    sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
    sa.Column("consumed_at", sa.DateTime(timezone=True), nullable=True),
    sa.Column(
        "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")
    ),
    sa.Column("version", sa.Integer, nullable=False, server_default=sa.text("0")),
)
