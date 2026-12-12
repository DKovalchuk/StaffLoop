"""SQLAlchemy tables for Administration and platform reference data."""

from __future__ import annotations

import sqlalchemy as sa

from staffloop.infrastructure.db.base import Base

locales = sa.Table(
    "locales",
    Base.metadata,
    sa.Column("code", sa.Text, primary_key=True),
    sa.Column("bcp47", sa.Text, nullable=False),
    sa.Column("is_default", sa.Boolean, nullable=False),
    sa.Column("fallback_code", sa.Text, nullable=True),
    sa.Column("sort_order", sa.Integer, nullable=False),
    sa.Column("is_active", sa.Boolean, nullable=False),
)

reference_namespaces = sa.Table(
    "reference_namespaces",
    Base.metadata,
    sa.Column("code", sa.Text, primary_key=True),
    sa.Column("is_extensible", sa.Boolean, nullable=False),
    sa.Column("description", sa.Text, nullable=True),
)

reference_labels = sa.Table(
    "reference_labels",
    Base.metadata,
    sa.Column("namespace_code", sa.Text, primary_key=True),
    sa.Column("item_code", sa.Text, primary_key=True),
    sa.Column("locale_code", sa.Text, primary_key=True),
    sa.Column("label", sa.Text, nullable=False),
    sa.Column("description", sa.Text, nullable=True),
)

permissions = sa.Table(
    "permissions",
    Base.metadata,
    sa.Column("code", sa.Text, primary_key=True),
    sa.Column("resource", sa.Text, nullable=False),
    sa.Column("action", sa.Text, nullable=False),
    sa.Column("is_system", sa.Boolean, nullable=False, server_default=sa.text("true")),
    sa.Column(
        "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")
    ),
)

roles = sa.Table(
    "roles",
    Base.metadata,
    sa.Column("id", sa.Uuid, primary_key=True),
    sa.Column("organization_id", sa.Uuid, nullable=False),
    sa.Column("code", sa.Text, nullable=False),
    sa.Column("scope_kind", sa.Text, nullable=False),
    sa.Column("rank", sa.Integer, nullable=False),
    sa.Column("is_system", sa.Boolean, nullable=False),
    sa.Column(
        "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")
    ),
    sa.Column(
        "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")
    ),
    sa.Column("version", sa.Integer, nullable=False, server_default=sa.text("0")),
)

role_permissions = sa.Table(
    "role_permissions",
    Base.metadata,
    sa.Column("role_id", sa.Uuid, primary_key=True),
    sa.Column("permission_code", sa.Text, primary_key=True),
)

user_role_assignments = sa.Table(
    "user_role_assignments",
    Base.metadata,
    sa.Column("id", sa.Uuid, primary_key=True),
    sa.Column("user_id", sa.Uuid, nullable=False),
    sa.Column("role_id", sa.Uuid, nullable=False),
    sa.Column("scope_type", sa.Text, nullable=False),
    sa.Column("scope_id", sa.Uuid, nullable=True),
    sa.Column("valid_from", sa.DateTime(timezone=True), nullable=False),
    sa.Column("valid_to", sa.DateTime(timezone=True), nullable=True),
    sa.Column("granted_by_user_id", sa.Uuid, nullable=True),
    sa.Column("reason", sa.Text, nullable=True),
    sa.Column(
        "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")
    ),
    sa.Column(
        "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")
    ),
    sa.Column("version", sa.Integer, nullable=False, server_default=sa.text("0")),
)
