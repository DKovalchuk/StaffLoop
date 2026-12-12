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
