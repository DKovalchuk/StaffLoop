"""SQLAlchemy tables for requisitions, candidates, interviews, scorecards and offers."""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from staffloop.infrastructure.db.base import Base

JSON = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")
UUID_ARRAY = postgresql.ARRAY(sa.Uuid)

requisitions = sa.Table(
    "requisitions",
    Base.metadata,
    sa.Column("id", sa.Uuid, primary_key=True),
    sa.Column("organization_id", sa.Uuid, nullable=False),
    sa.Column("org_unit_id", sa.Uuid, nullable=False),
    sa.Column("position_id", sa.Uuid, nullable=True),
    sa.Column("code", sa.Text, nullable=False),
    sa.Column("title", sa.Text, nullable=False),
    sa.Column("headcount", sa.Integer, nullable=False),
    sa.Column("term_type", sa.Text, nullable=False),
    sa.Column("fte", sa.Numeric(5, 2), nullable=False),
    sa.Column("salary_min", sa.Numeric(12, 2), nullable=False),
    sa.Column("salary_max", sa.Numeric(12, 2), nullable=False),
    sa.Column("currency", sa.Text, nullable=False),
    sa.Column("reason", sa.Text, nullable=False),
    sa.Column("target_start_date", sa.Date, nullable=False),
    sa.Column("hiring_manager_employee_id", sa.Uuid, nullable=False),
    sa.Column("requested_by_user_id", sa.Uuid, nullable=False),
    sa.Column("approved_by_user_id", sa.Uuid, nullable=True),
    sa.Column("opened_at", sa.DateTime(timezone=True), nullable=True),
    sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
    sa.Column("filled_at", sa.DateTime(timezone=True), nullable=True),
    sa.Column(
        "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")
    ),
    sa.Column(
        "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")
    ),
    sa.Column("version", sa.Integer, nullable=False, server_default=sa.text("0")),
)

candidates = sa.Table(
    "candidates",
    Base.metadata,
    sa.Column("id", sa.Uuid, primary_key=True),
    sa.Column("organization_id", sa.Uuid, nullable=False),
    sa.Column("requisition_id", sa.Uuid, nullable=False),
    sa.Column("person_id", sa.Uuid, nullable=True),
    sa.Column("first_name", sa.Text, nullable=False),
    sa.Column("last_name", sa.Text, nullable=False),
    sa.Column("email", sa.Text, nullable=False),
    sa.Column("phone", sa.Text, nullable=True),
    sa.Column("source", sa.Text, nullable=True),
    sa.Column("status", sa.Text, nullable=False),
    sa.Column("cv_document_id", sa.Uuid, nullable=True),
    sa.Column("cv_parsed", JSON, nullable=True),
    sa.Column("applied_at", sa.DateTime(timezone=True), nullable=False),
    sa.Column("rejected_at", sa.DateTime(timezone=True), nullable=True),
    sa.Column("rejection_reason", sa.Text, nullable=True),
    sa.Column(
        "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")
    ),
    sa.Column(
        "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")
    ),
    sa.Column("version", sa.Integer, nullable=False, server_default=sa.text("0")),
)

interviews = sa.Table(
    "interviews",
    Base.metadata,
    sa.Column("id", sa.Uuid, primary_key=True),
    sa.Column("organization_id", sa.Uuid, nullable=False),
    sa.Column("candidate_id", sa.Uuid, nullable=False),
    sa.Column("requisition_id", sa.Uuid, nullable=False),
    sa.Column("round", sa.Integer, nullable=False),
    sa.Column("scheduled_at", sa.DateTime(timezone=True), nullable=True),
    sa.Column("duration_minutes", sa.Integer, nullable=False),
    sa.Column("mode", sa.Text, nullable=False),
    sa.Column("interviewer_employee_ids", UUID_ARRAY, nullable=False),
    sa.Column("proposed_slots", JSON, nullable=True),
    sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
    sa.Column("cancelled_at", sa.DateTime(timezone=True), nullable=True),
    sa.Column(
        "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")
    ),
    sa.Column(
        "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")
    ),
    sa.Column("version", sa.Integer, nullable=False, server_default=sa.text("0")),
)

scorecards = sa.Table(
    "scorecards",
    Base.metadata,
    sa.Column("id", sa.Uuid, primary_key=True),
    sa.Column("organization_id", sa.Uuid, nullable=False),
    sa.Column("interview_id", sa.Uuid, nullable=False),
    sa.Column("interviewer_user_id", sa.Uuid, nullable=False),
    sa.Column("interviewer_employee_id", sa.Uuid, nullable=False),
    sa.Column("is_blind", sa.Boolean, nullable=False),
    sa.Column("recommendation", sa.Text, nullable=True),
    sa.Column("ratings", JSON, nullable=True),
    sa.Column("strengths", sa.Text, nullable=True),
    sa.Column("concerns", sa.Text, nullable=True),
    sa.Column("summary", sa.Text, nullable=True),
    sa.Column("content_hash", sa.Text, nullable=True),
    sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=True),
    sa.Column(
        "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")
    ),
    sa.Column(
        "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")
    ),
    sa.Column("version", sa.Integer, nullable=False, server_default=sa.text("0")),
)

offers = sa.Table(
    "offers",
    Base.metadata,
    sa.Column("id", sa.Uuid, primary_key=True),
    sa.Column("organization_id", sa.Uuid, nullable=False),
    sa.Column("candidate_id", sa.Uuid, nullable=False),
    sa.Column("requisition_id", sa.Uuid, nullable=False),
    sa.Column("offer_no", sa.Text, nullable=False),
    sa.Column("status", sa.Text, nullable=False),
    sa.Column("position_id", sa.Uuid, nullable=True),
    sa.Column("org_unit_id", sa.Uuid, nullable=False),
    sa.Column("work_schedule_id", sa.Uuid, nullable=True),
    sa.Column("term_type", sa.Text, nullable=False),
    sa.Column("fte", sa.Numeric(5, 2), nullable=False),
    sa.Column("salary_amount", sa.Numeric(12, 2), nullable=False),
    sa.Column("currency", sa.Text, nullable=False),
    sa.Column("start_date", sa.Date, nullable=False),
    sa.Column("end_date", sa.Date, nullable=True),
    sa.Column("probation_end_date", sa.Date, nullable=True),
    sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
    sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
    sa.Column("responded_at", sa.DateTime(timezone=True), nullable=True),
    sa.Column("acceptance_token_hash", sa.Text, nullable=True),
    sa.Column("token_expires_at", sa.DateTime(timezone=True), nullable=True),
    sa.Column("document_id", sa.Uuid, nullable=True),
    sa.Column("created_by_user_id", sa.Uuid, nullable=False),
    sa.Column(
        "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")
    ),
    sa.Column(
        "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")
    ),
    sa.Column("version", sa.Integer, nullable=False, server_default=sa.text("0")),
)
