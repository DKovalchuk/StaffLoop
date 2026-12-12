"""SQLAlchemy tables for absence types, leave balances and absences."""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from staffloop.infrastructure.db.base import Base

JSON = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")

absence_types = sa.Table(
    "absence_types",
    Base.metadata,
    sa.Column("id", sa.Uuid, primary_key=True),
    sa.Column("organization_id", sa.Uuid, nullable=False),
    sa.Column("code", sa.Text, nullable=False),
    sa.Column("unit", sa.Text, nullable=False),
    sa.Column("requires_approval", sa.Boolean, nullable=False),
    sa.Column("requires_documents", sa.Boolean, nullable=False),
    sa.Column("document_kind", sa.Text, nullable=True),
    sa.Column("document_gate", sa.Boolean, nullable=False),
    sa.Column("coverage_alert", sa.Boolean, nullable=False),
    sa.Column("paid", sa.Boolean, nullable=False),
    sa.Column("statutory", sa.Boolean, nullable=False),
    sa.Column("policy_only", sa.Boolean, nullable=False),
    sa.Column("max_days_per_year", sa.Numeric(8, 2), nullable=True),
    sa.Column("max_days_per_request", sa.Numeric(8, 2), nullable=True),
    sa.Column("min_split_part_days", sa.Numeric(8, 2), nullable=True),
    sa.Column("payment_config", JSON, nullable=True),
    sa.Column("variants", JSON, nullable=True),
    sa.Column("legal_basis", sa.Text, nullable=True),
    sa.Column("source_ref", sa.Text, nullable=True),
    sa.Column("verify", sa.Boolean, nullable=False),
    sa.Column("pending_reform", sa.Boolean, nullable=False),
    sa.Column("is_active", sa.Boolean, nullable=False),
    sa.Column(
        "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")
    ),
    sa.Column(
        "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")
    ),
    sa.Column("version", sa.Integer, nullable=False, server_default=sa.text("0")),
)

leave_balances = sa.Table(
    "leave_balances",
    Base.metadata,
    sa.Column("id", sa.Uuid, primary_key=True),
    sa.Column("organization_id", sa.Uuid, nullable=False),
    sa.Column("employee_id", sa.Uuid, nullable=False),
    sa.Column("absence_type_id", sa.Uuid, nullable=False),
    sa.Column("period_year", sa.Integer, nullable=False),
    sa.Column("unit", sa.Text, nullable=False),
    sa.Column("entitlement_days", sa.Numeric(8, 2), nullable=False),
    sa.Column("carried_over_days", sa.Numeric(8, 2), nullable=False),
    sa.Column("used_days", sa.Numeric(8, 2), nullable=False),
    sa.Column("pending_days", sa.Numeric(8, 2), nullable=False),
    sa.Column("adjustment_days", sa.Numeric(12, 2), nullable=False),
    sa.Column("expires_at", sa.Date, nullable=True),
    sa.Column(
        "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")
    ),
    sa.Column(
        "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")
    ),
    sa.Column("version", sa.Integer, nullable=False, server_default=sa.text("0")),
)

absences = sa.Table(
    "absences",
    Base.metadata,
    sa.Column("id", sa.Uuid, primary_key=True),
    sa.Column("organization_id", sa.Uuid, nullable=False),
    sa.Column("employee_id", sa.Uuid, nullable=False),
    sa.Column("absence_type_id", sa.Uuid, nullable=False),
    sa.Column("request_id", sa.Uuid, nullable=True),
    sa.Column("status", sa.Text, nullable=False),
    sa.Column("starts_on", sa.Date, nullable=False),
    sa.Column("ends_on", sa.Date, nullable=False),
    sa.Column("unit", sa.Text, nullable=False),
    sa.Column("days_count", sa.Numeric(8, 2), nullable=False),
    sa.Column("working_days_count", sa.Numeric(8, 2), nullable=False),
    sa.Column("hours_count", sa.Numeric(8, 2), nullable=False),
    sa.Column("document_id", sa.Uuid, nullable=True),
    sa.Column("pay_split", JSON, nullable=True),
    sa.Column("coverage_snapshot", JSON, nullable=True),
    sa.Column("coverage_alert", sa.Boolean, nullable=False),
    sa.Column("recorded_by_user_id", sa.Uuid, nullable=True),
    sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=True),
    sa.Column(
        "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")
    ),
    sa.Column(
        "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")
    ),
    sa.Column("version", sa.Integer, nullable=False, server_default=sa.text("0")),
)

accrual_rules = sa.Table(
    "accrual_rules",
    Base.metadata,
    sa.Column("id", sa.Uuid, primary_key=True),
    sa.Column("organization_id", sa.Uuid, nullable=False),
    sa.Column("absence_type_id", sa.Uuid, nullable=False),
    sa.Column("code", sa.Text, nullable=False),
    sa.Column("method", sa.Text, nullable=False),
    sa.Column("days_per_year", sa.Numeric(8, 2), nullable=False),
    sa.Column("waiting_period_months", sa.Integer, nullable=False),
    sa.Column("prorate_by_fte", sa.Boolean, nullable=False),
    sa.Column("effective_from", sa.Date, nullable=False),
    sa.Column("effective_to", sa.Date, nullable=True),
    sa.Column("legal_basis", sa.Text, nullable=True),
    sa.Column("source_ref", sa.Text, nullable=True),
    sa.Column("verify", sa.Boolean, nullable=False),
    sa.Column("pending_reform", sa.Boolean, nullable=False),
    sa.Column("is_active", sa.Boolean, nullable=False),
    sa.Column(
        "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")
    ),
    sa.Column(
        "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")
    ),
    sa.Column("version", sa.Integer, nullable=False, server_default=sa.text("0")),
)
