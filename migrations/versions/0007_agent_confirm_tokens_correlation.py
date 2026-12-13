"""schema v6: agent confirm tokens, canonical agent scopes and audit correlation

T11a makes `agent_tokens.scopes text[]` the canonical shape (D-42) instead of the
`agent_token_scopes` join table, adds the single-use `agent_confirm_tokens` store (D-43), and
adds the nullable `audit_logs.correlation_id` column used by SPEC/20 (D-50). The token scope
backfill is deterministic; an existing token without a scope aborts the migration instead of
silently producing an unusable credential.

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-13
"""

from __future__ import annotations

from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None

UPGRADE = r"""
ALTER TABLE agent_tokens ADD COLUMN IF NOT EXISTS scopes text[];

UPDATE agent_tokens t
SET scopes = COALESCE(
    (
        SELECT array_agg(s.scope_code ORDER BY s.scope_code)
        FROM agent_token_scopes s
        WHERE s.agent_token_id = t.id
    ),
    '{}'::text[]
);

ALTER TABLE agent_tokens ALTER COLUMN scopes SET NOT NULL;

ALTER TABLE agent_tokens
    ADD CONSTRAINT ck_agent_tokens_scopes CHECK (
        cardinality(scopes) >= 1
        AND scopes <@ ARRAY['employee', 'manager', 'director', 'hr', 'interviewer',
                            'candidate_token', 'accountant', 'task_owner']::text[]
    );

DROP TABLE agent_token_scopes;

ALTER TABLE audit_logs ADD COLUMN correlation_id uuid;
CREATE INDEX ix_audit_logs_correlation
    ON audit_logs (correlation_id)
    WHERE correlation_id IS NOT NULL;

CREATE TABLE agent_confirm_tokens (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id uuid NOT NULL REFERENCES organizations (id) ON DELETE RESTRICT,
    agent_token_id uuid REFERENCES agent_tokens (id) ON DELETE CASCADE,
    offer_token_hash text,
    tool text NOT NULL,
    subject_user_id uuid REFERENCES users (id) ON DELETE SET NULL,
    token_hash text NOT NULL,
    arguments_hash text NOT NULL,
    preview_hash text NOT NULL,
    facts_hash text,
    correlation_id uuid,
    consumed_at timestamptz,
    expires_at timestamptz NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    version integer NOT NULL DEFAULT 0,
    CONSTRAINT uq_agent_confirm_tokens_hash UNIQUE (token_hash),
    CONSTRAINT ck_agent_confirm_tokens_hash CHECK (token_hash ~ '^[0-9a-f]{64}$'),
    CONSTRAINT ck_agent_confirm_tokens_args CHECK (arguments_hash ~ '^[0-9a-f]{64}$'),
    CONSTRAINT ck_agent_confirm_tokens_preview CHECK (preview_hash ~ '^[0-9a-f]{64}$'),
    CONSTRAINT ck_agent_confirm_tokens_facts CHECK (facts_hash IS NULL OR facts_hash ~ '^[0-9a-f]{64}$'),
    CONSTRAINT ck_agent_confirm_tokens_offer CHECK (offer_token_hash IS NULL OR offer_token_hash ~ '^[0-9a-f]{64}$'),
    CONSTRAINT ck_agent_confirm_tokens_principal CHECK (
        agent_token_id IS NOT NULL OR offer_token_hash IS NOT NULL
    ),
    CONSTRAINT ck_agent_confirm_tokens_expiry CHECK (expires_at > created_at)
);
CREATE INDEX ix_agent_confirm_tokens_expiry ON agent_confirm_tokens (expires_at);
CREATE INDEX ix_agent_confirm_tokens_token
    ON agent_confirm_tokens (agent_token_id, consumed_at);
COMMENT ON TABLE agent_confirm_tokens IS
    'Single-use two-phase confirmation tokens. Only sha256(token) is stored; TTL 600 seconds.';
COMMENT ON COLUMN audit_logs.correlation_id IS
    'End-to-end operation correlation id; SPEC/20_TRACING.md.';
"""

DOWNGRADE = r"""
DROP TABLE IF EXISTS agent_confirm_tokens;

DROP INDEX IF EXISTS ix_audit_logs_correlation;
ALTER TABLE audit_logs DROP COLUMN IF EXISTS correlation_id;

CREATE TABLE agent_token_scopes (
    agent_token_id uuid NOT NULL REFERENCES agent_tokens (id) ON DELETE CASCADE,
    scope_code text NOT NULL,
    PRIMARY KEY (agent_token_id, scope_code),
    CONSTRAINT ck_agent_token_scopes_code CHECK (scope_code <> '')
);
CREATE INDEX ix_agent_token_scopes_code ON agent_token_scopes (scope_code);

INSERT INTO agent_token_scopes (agent_token_id, scope_code)
SELECT id, unnest(scopes) FROM agent_tokens;

ALTER TABLE agent_tokens DROP CONSTRAINT IF EXISTS ck_agent_tokens_scopes;
ALTER TABLE agent_tokens DROP COLUMN IF EXISTS scopes;
"""


def upgrade() -> None:
    """Apply schema v6."""
    op.execute("SET LOCAL lock_timeout = '3s'")
    op.execute(UPGRADE)


def downgrade() -> None:
    """Restore the join-table scope shape and remove the v6 objects."""
    op.execute("SET LOCAL lock_timeout = '3s'")
    op.execute(DOWNGRADE)
