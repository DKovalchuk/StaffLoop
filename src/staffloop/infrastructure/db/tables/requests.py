"""SQLAlchemy tables for approval policies, requests and approval steps."""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from staffloop.infrastructure.db.base import Base

JSON = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")

approval_policies = sa.Table(
    "approval_policies",
    Base.metadata,
    sa.Column("id", sa.Uuid, primary_key=True),
    sa.Column("organization_id", sa.Uuid, nullable=False),
    sa.Column("code", sa.Text, nullable=False),
    sa.Column("name", sa.Text, nullable=False),
    sa.Column("domain", sa.Text, nullable=False),
    sa.Column("version_no", sa.Integer, nullable=False),
    sa.Column("effective_from", sa.Date, nullable=False),
    sa.Column("effective_to", sa.Date, nullable=True),
    sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
    sa.Column("superseded_at", sa.DateTime(timezone=True), nullable=True),
    sa.Column("legal_basis", sa.Text, nullable=True),
    sa.Column("source_ref", sa.Text, nullable=True),
    sa.Column("verify", sa.Boolean, nullable=False),
    sa.Column("pending_reform", sa.Boolean, nullable=False),
    sa.Column("description", sa.Text, nullable=True),
    sa.Column(
        "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")
    ),
    sa.Column(
        "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")
    ),
    sa.Column("version", sa.Integer, nullable=False, server_default=sa.text("0")),
)

requests = sa.Table(
    "requests",
    Base.metadata,
    sa.Column("id", sa.Uuid, primary_key=True),
    sa.Column("organization_id", sa.Uuid, nullable=False),
    sa.Column("request_no", sa.Text, nullable=False),
    sa.Column("request_type", sa.Text, nullable=False),
    sa.Column("absence_type_id", sa.Uuid, nullable=True),
    sa.Column("subject_employee_id", sa.Uuid, nullable=False),
    sa.Column("requested_by_user_id", sa.Uuid, nullable=False),
    sa.Column("created_by_user_id", sa.Uuid, nullable=False),
    sa.Column("org_unit_id", sa.Uuid, nullable=False),
    sa.Column("starts_on", sa.Date, nullable=True),
    sa.Column("ends_on", sa.Date, nullable=True),
    sa.Column("unit", sa.Text, nullable=True),
    sa.Column("days_count", sa.Numeric(8, 2), nullable=True),
    sa.Column("hours_count", sa.Numeric(8, 2), nullable=True),
    sa.Column("status", sa.Text, nullable=False),
    sa.Column("policy_id", sa.Uuid, nullable=True),
    sa.Column("policy_version", sa.Integer, nullable=True),
    sa.Column("current_approver_user_id", sa.Uuid, nullable=True),
    sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=True),
    sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
    sa.Column("materialized_at", sa.DateTime(timezone=True), nullable=True),
    sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
    sa.Column("cancelled_at", sa.DateTime(timezone=True), nullable=True),
    sa.Column("vetoed_at", sa.DateTime(timezone=True), nullable=True),
    sa.Column("veto_until", sa.DateTime(timezone=True), nullable=True),
    sa.Column("reason", sa.Text, nullable=True),
    sa.Column("decision_note", sa.Text, nullable=True),
    sa.Column(
        "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")
    ),
    sa.Column(
        "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")
    ),
    sa.Column("version", sa.Integer, nullable=False, server_default=sa.text("0")),
)

approvals = sa.Table(
    "approvals",
    Base.metadata,
    sa.Column("id", sa.Uuid, primary_key=True),
    sa.Column("request_id", sa.Uuid, nullable=False),
    sa.Column("step_no", sa.Integer, nullable=False),
    sa.Column("approver_user_id", sa.Uuid, nullable=False),
    sa.Column("delegated_from_user_id", sa.Uuid, nullable=True),
    sa.Column("is_fallback", sa.Boolean, nullable=False),
    sa.Column("status", sa.Text, nullable=False),
    sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
    sa.Column("comment", sa.Text, nullable=True),
    sa.Column(
        "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")
    ),
    sa.Column(
        "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")
    ),
    sa.Column("version", sa.Integer, nullable=False, server_default=sa.text("0")),
)


decision_traces = sa.Table(
    "decision_traces",
    Base.metadata,
    sa.Column("id", sa.Uuid, primary_key=True),
    sa.Column("organization_id", sa.Uuid, nullable=False),
    sa.Column("request_id", sa.Uuid, nullable=False),
    sa.Column("policy_id", sa.Uuid, nullable=False),
    sa.Column("policy_version", sa.Integer, nullable=False),
    sa.Column("policy_effective_from", sa.Date, nullable=False),
    sa.Column("evaluator_version", sa.Text, nullable=False),
    sa.Column("evaluated_at", sa.DateTime(timezone=True), nullable=False),
    sa.Column("actor_user_id", sa.Uuid, nullable=True),
    sa.Column("correlation_id", sa.Uuid, nullable=True),
    sa.Column("facts_snapshot", JSON, nullable=False),
    sa.Column("facts_hash", sa.Text, nullable=False),
    sa.Column("rules_evaluated", JSON, nullable=False),
    sa.Column("matched_rule_id", sa.Text, nullable=False),
    sa.Column("outcome", sa.Text, nullable=False),
    sa.Column("request_status_after", sa.Text, nullable=False),
    sa.Column("reason_code", sa.Text, nullable=False),
    sa.Column("required_role", sa.Text, nullable=True),
    sa.Column("approver_selector", sa.Text, nullable=True),
    sa.Column("alternatives", JSON, nullable=True),
    sa.Column("error", JSON, nullable=True),
    sa.Column("veto", JSON, nullable=True),
    sa.Column("duration_ms", sa.Integer, nullable=True),
    sa.Column(
        "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")
    ),
)


policy_rules = sa.Table(
    "policy_rules",
    Base.metadata,
    sa.Column("id", sa.Uuid, primary_key=True),
    sa.Column("approval_policy_id", sa.Uuid, nullable=False),
    sa.Column("code", sa.Text, nullable=False),
    sa.Column("priority", sa.Integer, nullable=False),
    sa.Column("condition", JSON, nullable=False),
    sa.Column("outcome", sa.Text, nullable=False),
    sa.Column("reason_code", sa.Text, nullable=False),
    sa.Column("explanation_key", sa.Text, nullable=False),
    sa.Column("stop_processing", sa.Boolean, nullable=False, server_default=sa.text("true")),
    sa.Column("is_fallback", sa.Boolean, nullable=False, server_default=sa.text("false")),
    sa.Column(
        "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")
    ),
    sa.Column(
        "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")
    ),
    sa.Column("version", sa.Integer, nullable=False, server_default=sa.text("0")),
)
