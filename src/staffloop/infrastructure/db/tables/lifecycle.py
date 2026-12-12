"""SQLAlchemy table for lifecycle tasks (onboarding today, offboarding with T09)."""

from __future__ import annotations

import sqlalchemy as sa

from staffloop.infrastructure.db.base import Base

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
