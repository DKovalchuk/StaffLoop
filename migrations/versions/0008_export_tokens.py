"""schema v8: one-time payroll export download tokens (SPEC/04 export_tokens)."""

from __future__ import annotations

from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None

UPGRADE = r"""
CREATE TABLE export_tokens (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id uuid NOT NULL REFERENCES organizations (id) ON DELETE RESTRICT,
    agent_token_id uuid REFERENCES agent_tokens (id) ON DELETE CASCADE,
    user_id uuid NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    period_month date NOT NULL,
    export_kind text NOT NULL REFERENCES export_kinds (code),
    token_hash text NOT NULL,
    expires_at timestamptz NOT NULL,
    consumed_at timestamptz,
    created_at timestamptz NOT NULL DEFAULT now(),
    version integer NOT NULL DEFAULT 0,
    CONSTRAINT uq_export_tokens_hash UNIQUE (token_hash),
    CONSTRAINT ck_export_tokens_hash CHECK (token_hash ~ '^[0-9a-f]{64}$'),
    CONSTRAINT ck_export_tokens_period CHECK (
        period_month = date_trunc('month', period_month::timestamp)::date
    ),
    CONSTRAINT ck_export_tokens_expiry CHECK (expires_at > created_at)
);
CREATE INDEX ix_export_tokens_expiry ON export_tokens (expires_at);
CREATE INDEX ix_export_tokens_token ON export_tokens (user_id, consumed_at);
COMMENT ON TABLE export_tokens IS
    'One-time payroll download tokens. Only sha256(token) is stored; TTL 300 seconds.';
"""

DOWNGRADE = r"""
DROP TABLE IF EXISTS export_tokens;
"""


def upgrade() -> None:
    """Apply schema v8."""
    op.execute("SET LOCAL lock_timeout = '3s'")
    op.execute(UPGRADE)


def downgrade() -> None:
    """Remove the v8 token store."""
    op.execute("SET LOCAL lock_timeout = '3s'")
    op.execute(DOWNGRADE)
