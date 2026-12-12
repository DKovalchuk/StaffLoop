"""SQLAlchemy tables for availability configuration: coverage and blackout windows."""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from staffloop.infrastructure.db.base import Base

JSON = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")

coverage_requirements = sa.Table(
    "coverage_requirements",
    Base.metadata,
    sa.Column("id", sa.Uuid, primary_key=True),
    sa.Column("organization_id", sa.Uuid, nullable=False),
    sa.Column("org_unit_id", sa.Uuid, nullable=False),
    sa.Column("code", sa.Text, nullable=False),
    sa.Column("name", sa.Text, nullable=False),
    sa.Column("scope", sa.Text, nullable=False),
    sa.Column("applies_to_role", sa.Text, nullable=True),
    sa.Column("minimum_staff", sa.Integer, nullable=False),
    sa.Column("minimum_fte", sa.Numeric(5, 2), nullable=False),
    sa.Column("max_concurrent_absence", sa.Integer, nullable=True),
    sa.Column(
        "applies_on",
        sa.Text,
        nullable=False,
        server_default=sa.text("'working_days'"),
    ),
    sa.Column("days_of_week", JSON, nullable=True),
    sa.Column(
        "includes_holidays",
        sa.Boolean,
        nullable=False,
        server_default=sa.text("false"),
    ),
    sa.Column("severity", sa.Text, nullable=False),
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

blackout_periods = sa.Table(
    "blackout_periods",
    Base.metadata,
    sa.Column("id", sa.Uuid, primary_key=True),
    sa.Column("organization_id", sa.Uuid, nullable=False),
    sa.Column("org_unit_id", sa.Uuid, nullable=True),
    sa.Column("code", sa.Text, nullable=False),
    sa.Column("name", sa.Text, nullable=False),
    sa.Column("starts_on", sa.Date, nullable=False),
    sa.Column("ends_on", sa.Date, nullable=False),
    sa.Column("reason", sa.Text, nullable=False),
    sa.Column("affects_absence_types", JSON, nullable=False),
    sa.Column("blocks_auto_approval", sa.Boolean, nullable=False),
    sa.Column("allows_exceptions", sa.Boolean, nullable=False),
    sa.Column("created_by_user_id", sa.Uuid, nullable=True),
    sa.Column(
        "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")
    ),
    sa.Column(
        "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")
    ),
    sa.Column("version", sa.Integer, nullable=False, server_default=sa.text("0")),
)
