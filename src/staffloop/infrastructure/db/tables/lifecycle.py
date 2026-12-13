"""SQLAlchemy tables for offboarding, lifecycle tasks and the notice rules."""

from __future__ import annotations

import sqlalchemy as sa

from staffloop.infrastructure.db.base import Base

notice_rules = sa.Table(
    "notice_rules",
    Base.metadata,
    sa.Column("id", sa.Uuid, primary_key=True),
    sa.Column("organization_id", sa.Uuid, nullable=False),
    sa.Column("code", sa.Text, nullable=False),
    sa.Column("effect", sa.Text, nullable=False),
    sa.Column("position_kind", sa.Text, nullable=True),
    sa.Column("notice_days", sa.Integer, nullable=False),
    sa.Column("notice_unit", sa.Text, nullable=False),
    sa.Column("withdrawal_days", sa.Integer, nullable=True),
    sa.Column("legal_basis", sa.Text, nullable=True),
    sa.Column("source_ref", sa.Text, nullable=True),
    sa.Column("verify", sa.Boolean, nullable=False),
    sa.Column("effective_from", sa.Date, nullable=False),
    sa.Column("effective_to", sa.Date, nullable=True),
    sa.Column("is_active", sa.Boolean, nullable=False),
    sa.Column(
        "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")
    ),
    sa.Column(
        "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")
    ),
    sa.Column("version", sa.Integer, nullable=False, server_default=sa.text("0")),
)

compensation_rules = sa.Table(
    "compensation_rules",
    Base.metadata,
    sa.Column("id", sa.Uuid, primary_key=True),
    sa.Column("organization_id", sa.Uuid, nullable=False),
    sa.Column("code", sa.Text, nullable=False),
    sa.Column("method", sa.Text, nullable=False),
    sa.Column("absence_type_id", sa.Uuid, nullable=True),
    sa.Column("rate_basis", sa.Text, nullable=False),
    sa.Column("multiplier", sa.Numeric(6, 3), nullable=False),
    sa.Column("includes_allowances", sa.Boolean, nullable=False),
    sa.Column("legal_basis", sa.Text, nullable=True),
    sa.Column("source_ref", sa.Text, nullable=True),
    sa.Column("verify", sa.Boolean, nullable=False),
    sa.Column("effective_from", sa.Date, nullable=False),
    sa.Column("effective_to", sa.Date, nullable=True),
    sa.Column("is_active", sa.Boolean, nullable=False),
    sa.Column(
        "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")
    ),
    sa.Column(
        "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")
    ),
    sa.Column("version", sa.Integer, nullable=False, server_default=sa.text("0")),
)

offboarding_cases = sa.Table(
    "offboarding_cases",
    Base.metadata,
    sa.Column("id", sa.Uuid, primary_key=True),
    sa.Column("organization_id", sa.Uuid, nullable=False),
    sa.Column("employee_id", sa.Uuid, nullable=False),
    sa.Column("case_no", sa.Text, nullable=False),
    sa.Column("status", sa.Text, nullable=False),
    sa.Column("reason", sa.Text, nullable=False),
    sa.Column("initiated_at", sa.DateTime(timezone=True), nullable=False),
    sa.Column("notice_start_date", sa.Date, nullable=True),
    sa.Column("last_working_day", sa.Date, nullable=True),
    sa.Column("termination_date", sa.Date, nullable=True),
    sa.Column("notice_days", sa.Integer, nullable=True),
    sa.Column("notice_basis", sa.Text, nullable=True),
    sa.Column("resignation_received_on", sa.Date, nullable=True),
    sa.Column("withdrawal_deadline", sa.Date, nullable=True),
    sa.Column("withdrawal_received_on", sa.Date, nullable=True),
    sa.Column("unused_leave_days", sa.Numeric(8, 2), nullable=True),
    sa.Column("compensation_amount", sa.Numeric(12, 2), nullable=True),
    sa.Column("currency", sa.Text, nullable=True),
    sa.Column("settled_at", sa.DateTime(timezone=True), nullable=True),
    sa.Column("terminated_at", sa.DateTime(timezone=True), nullable=True),
    sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
    sa.Column("cancelled_at", sa.DateTime(timezone=True), nullable=True),
    sa.Column("initiated_by_user_id", sa.Uuid, nullable=False),
    sa.Column("approved_by_user_id", sa.Uuid, nullable=True),
    sa.Column(
        "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")
    ),
    sa.Column(
        "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")
    ),
    sa.Column("version", sa.Integer, nullable=False, server_default=sa.text("0")),
)

lifecycle_tasks = sa.Table(
    "lifecycle_tasks",
    Base.metadata,
    sa.Column("id", sa.Uuid, primary_key=True),
    sa.Column("organization_id", sa.Uuid, nullable=False),
    sa.Column("employee_id", sa.Uuid, nullable=True),
    sa.Column("offboarding_case_id", sa.Uuid, nullable=True),
    sa.Column("task_type", sa.Text, nullable=False),
    sa.Column("title", sa.Text, nullable=False),
    sa.Column("description", sa.Text, nullable=True),
    sa.Column("assigned_user_id", sa.Uuid, nullable=True),
    sa.Column("status", sa.Text, nullable=False),
    sa.Column("due_at", sa.DateTime(timezone=True), nullable=True),
    sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
    sa.Column("completed_by_user_id", sa.Uuid, nullable=True),
    sa.Column("sequence", sa.Integer, nullable=False),
    sa.Column("blocked_reason", sa.Text, nullable=True),
    sa.Column(
        "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")
    ),
    sa.Column(
        "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")
    ),
    sa.Column("version", sa.Integer, nullable=False, server_default=sa.text("0")),
)
