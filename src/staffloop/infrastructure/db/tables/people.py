"""SQLAlchemy tables for the People, Employment and Schedule aggregates.

Only the columns read or written by the aggregates are declared. The database, not the
ORM metadata, owns the constraints and the deferred current-contract FK.
"""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from staffloop.infrastructure.db.base import Base

JSON = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")

work_schedules = sa.Table(
    "work_schedules",
    Base.metadata,
    sa.Column("id", sa.Uuid, primary_key=True),
    sa.Column("organization_id", sa.Uuid, nullable=False),
    sa.Column("code", sa.Text, nullable=False),
    sa.Column("name", sa.Text, nullable=False),
    sa.Column("kind", sa.Text, nullable=False),
    sa.Column("timezone", sa.Text, nullable=False),
    sa.Column("weekly_hours", sa.Numeric(5, 2), nullable=False),
    sa.Column("workdays", JSON, nullable=True),
    sa.Column("daily_hours", sa.Numeric(4, 2), nullable=True),
    sa.Column("break_minutes", sa.Integer, nullable=False),
    sa.Column("fte", sa.Numeric(5, 2), nullable=False),
    sa.Column("rotation_cycle_days", sa.Integer, nullable=True),
    sa.Column("rotation_on_days", sa.Integer, nullable=True),
    sa.Column("rotation_anchor_date", sa.Date, nullable=True),
    sa.Column("is_active", sa.Boolean, nullable=False),
    sa.Column("effective_from", sa.Date, nullable=False),
    sa.Column("effective_to", sa.Date, nullable=True),
    sa.Column(
        "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")
    ),
    sa.Column(
        "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")
    ),
    sa.Column("version", sa.Integer, nullable=False, server_default=sa.text("0")),
)

positions = sa.Table(
    "positions",
    Base.metadata,
    sa.Column("id", sa.Uuid, primary_key=True),
    sa.Column("organization_id", sa.Uuid, nullable=False),
    sa.Column("org_unit_id", sa.Uuid, nullable=False),
    sa.Column("code", sa.Text, nullable=False),
    sa.Column("title", sa.Text, nullable=False),
    sa.Column("role_family", sa.Text, nullable=False),
    sa.Column("fte", sa.Numeric(5, 2), nullable=False),
    sa.Column("is_manager", sa.Boolean, nullable=False),
    sa.Column("default_schedule_id", sa.Uuid, nullable=True),
    sa.Column("is_active", sa.Boolean, nullable=False),
    sa.Column(
        "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")
    ),
    sa.Column(
        "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")
    ),
    sa.Column("version", sa.Integer, nullable=False, server_default=sa.text("0")),
)

employees = sa.Table(
    "employees",
    Base.metadata,
    sa.Column("id", sa.Uuid, primary_key=True),
    sa.Column("organization_id", sa.Uuid, nullable=False),
    sa.Column("person_id", sa.Uuid, nullable=False),
    sa.Column("employee_no", sa.Text, nullable=False),
    sa.Column("org_unit_id", sa.Uuid, nullable=False),
    sa.Column("position_id", sa.Uuid, nullable=True),
    sa.Column("manager_employee_id", sa.Uuid, nullable=True),
    sa.Column("status", sa.Text, nullable=False),
    sa.Column("hire_date", sa.Date, nullable=False),
    sa.Column("probation_start_date", sa.Date, nullable=True),
    sa.Column("probation_end_date", sa.Date, nullable=True),
    sa.Column("termination_date", sa.Date, nullable=True),
    sa.Column("termination_reason", sa.Text, nullable=True),
    sa.Column("fte", sa.Numeric(5, 2), nullable=False),
    sa.Column("schedule_id", sa.Uuid, nullable=False),
    sa.Column("current_contract_id", sa.Uuid, nullable=True),
    sa.Column(
        "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")
    ),
    sa.Column(
        "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")
    ),
    sa.Column("version", sa.Integer, nullable=False, server_default=sa.text("0")),
)

employment_contracts = sa.Table(
    "employment_contracts",
    Base.metadata,
    sa.Column("id", sa.Uuid, primary_key=True),
    sa.Column("organization_id", sa.Uuid, nullable=False),
    sa.Column("employee_id", sa.Uuid, nullable=False),
    sa.Column("contract_no", sa.Text, nullable=False),
    sa.Column("contract_type", sa.Text, nullable=False),
    sa.Column("term_type", sa.Text, nullable=False),
    sa.Column("start_date", sa.Date, nullable=False),
    sa.Column("end_date", sa.Date, nullable=True),
    sa.Column("probation_applies", sa.Boolean, nullable=False),
    sa.Column("probation_months", sa.Numeric(3, 1), nullable=True),
    sa.Column("probation_end_date", sa.Date, nullable=True),
    sa.Column("weekly_hours", sa.Numeric(5, 2), nullable=False),
    sa.Column("fte", sa.Numeric(5, 2), nullable=False),
    sa.Column("gross_salary", sa.Numeric(12, 2), nullable=False),
    sa.Column("currency", sa.Text, nullable=False),
    sa.Column("signed_at", sa.DateTime(timezone=True), nullable=True),
    sa.Column("effective_from", sa.Date, nullable=False),
    sa.Column("effective_to", sa.Date, nullable=True),
    sa.Column("terminated_at", sa.Date, nullable=True),
    sa.Column("termination_reason", sa.Text, nullable=True),
    sa.Column("is_current", sa.Boolean, nullable=False),
    sa.Column(
        "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")
    ),
    sa.Column(
        "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")
    ),
    sa.Column("version", sa.Integer, nullable=False, server_default=sa.text("0")),
)
