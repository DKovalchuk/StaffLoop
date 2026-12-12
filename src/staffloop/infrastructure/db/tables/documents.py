"""SQLAlchemy tables for generated documents and their templates."""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from staffloop.infrastructure.db.base import Base

JSON = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")

document_templates = sa.Table(
    "document_templates",
    Base.metadata,
    sa.Column("id", sa.Uuid, primary_key=True),
    sa.Column("organization_id", sa.Uuid, nullable=False),
    sa.Column("family", sa.Text, nullable=False),
    sa.Column("locale", sa.Text, nullable=False),
    sa.Column("template_version", sa.Integer, nullable=False),
    sa.Column("storage_key", sa.Text, nullable=False),
    sa.Column("file_name", sa.Text, nullable=False),
    sa.Column("sha256", sa.Text, nullable=False),
    sa.Column("fields", JSON, nullable=False),
    sa.Column("is_active", sa.Boolean, nullable=False),
    sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
    sa.Column("retired_at", sa.DateTime(timezone=True), nullable=True),
    sa.Column(
        "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")
    ),
    sa.Column(
        "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")
    ),
    sa.Column("version", sa.Integer, nullable=False, server_default=sa.text("0")),
)

documents = sa.Table(
    "documents",
    Base.metadata,
    sa.Column("id", sa.Uuid, primary_key=True),
    sa.Column("organization_id", sa.Uuid, nullable=False),
    sa.Column("family", sa.Text, nullable=False),
    sa.Column("order_type", sa.Text, nullable=True),
    sa.Column("locale", sa.Text, nullable=False),
    sa.Column("template_id", sa.Uuid, nullable=False),
    sa.Column("template_version", sa.Integer, nullable=False),
    sa.Column("template_sha256", sa.Text, nullable=False),
    sa.Column("status", sa.Text, nullable=False),
    sa.Column("doc_number", sa.Text, nullable=True),
    sa.Column("issued_on", sa.Date, nullable=True),
    sa.Column("employee_id", sa.Uuid, nullable=True),
    sa.Column("candidate_id", sa.Uuid, nullable=True),
    sa.Column("offer_id", sa.Uuid, nullable=True),
    sa.Column("request_id", sa.Uuid, nullable=True),
    sa.Column("offboarding_case_id", sa.Uuid, nullable=True),
    sa.Column("file_name", sa.Text, nullable=True),
    sa.Column("storage_key", sa.Text, nullable=True),
    sa.Column("mime_type", sa.Text, nullable=False),
    sa.Column("size_bytes", sa.Integer, nullable=True),
    sa.Column("sha256", sa.Text, nullable=True),
    sa.Column("generated_at", sa.DateTime(timezone=True), nullable=True),
    sa.Column("voided_at", sa.DateTime(timezone=True), nullable=True),
    sa.Column("voided_reason", sa.Text, nullable=True),
    sa.Column(
        "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")
    ),
    sa.Column(
        "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")
    ),
    sa.Column("version", sa.Integer, nullable=False, server_default=sa.text("0")),
)


notifications = sa.Table(
    "notifications",
    Base.metadata,
    sa.Column("id", sa.Uuid, primary_key=True),
    sa.Column("organization_id", sa.Uuid, nullable=False),
    sa.Column("recipient_user_id", sa.Uuid, nullable=False),
    sa.Column("channel", sa.Text, nullable=False),
    sa.Column("template_key", sa.Text, nullable=False),
    sa.Column("subject", sa.Text, nullable=True),
    sa.Column("body", sa.Text, nullable=True),
    sa.Column("locale", sa.Text, nullable=False, server_default=sa.text("'ru'")),
    sa.Column("payload", JSON, nullable=False, server_default=sa.text("'{}'::jsonb")),
    sa.Column("related_entity_type", sa.Text, nullable=True),
    sa.Column("related_entity_id", sa.Uuid, nullable=True),
    sa.Column(
        "queued_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")
    ),
    sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
    sa.Column("read_at", sa.DateTime(timezone=True), nullable=True),
    sa.Column("failed_at", sa.DateTime(timezone=True), nullable=True),
    sa.Column("failure_count", sa.Integer, nullable=False, server_default=sa.text("0")),
    sa.Column("last_error", sa.Text, nullable=True),
    sa.Column(
        "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")
    ),
    sa.Column(
        "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")
    ),
    sa.Column("version", sa.Integer, nullable=False, server_default=sa.text("0")),
)

payroll_export_rows = sa.Table(
    "payroll_export_rows",
    Base.metadata,
    sa.Column("id", sa.Uuid, primary_key=True),
    sa.Column("organization_id", sa.Uuid, nullable=False),
    sa.Column("employee_id", sa.Uuid, nullable=False),
    sa.Column("absence_id", sa.Uuid, nullable=True),
    sa.Column("export_kind", sa.Text, nullable=False),
    sa.Column("period_month", sa.Date, nullable=False),
    sa.Column("pay_code", sa.Text, nullable=False),
    sa.Column("absence_type_code", sa.Text, nullable=True),
    sa.Column("days", sa.Numeric(8, 2), nullable=False, server_default=sa.text("0")),
    sa.Column("hours", sa.Numeric(8, 2), nullable=False, server_default=sa.text("0")),
    sa.Column("amount", sa.Numeric(12, 2), nullable=True),
    sa.Column("currency", sa.Text, nullable=True),
    sa.Column("description", sa.Text, nullable=True),
    sa.Column("export_batch_id", sa.Uuid, nullable=True),
    sa.Column(
        "generated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")
    ),
    sa.Column(
        "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")
    ),
    sa.Column(
        "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")
    ),
    sa.Column("version", sa.Integer, nullable=False, server_default=sa.text("0")),
)
