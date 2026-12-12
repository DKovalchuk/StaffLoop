"""audit actor context: role, delegation, on-behalf-of, outcome, error code

Revision ID: 0004
Revises: 0002
Create Date: 2026-12-12

Pre-release schema change: T02 seeds no audit rows, so the hash payload extension does not
rewrite an existing chain. The append-only trigger stays in force; the new columns are
written by the application, never by an UPDATE.
"""

from __future__ import annotations

from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None

UPGRADE = r"""
ALTER TABLE audit_logs
    ADD COLUMN actor_role text,
    ADD COLUMN on_behalf_of_user_id uuid REFERENCES users (id) ON DELETE SET NULL,
    ADD COLUMN delegation_id uuid REFERENCES delegation_rules (id) ON DELETE SET NULL,
    ADD COLUMN outcome text NOT NULL DEFAULT 'success',
    ADD COLUMN error_code text;

ALTER TABLE audit_logs
    ADD CONSTRAINT ck_audit_logs_outcome
    CHECK (outcome IN ('success', 'denied', 'error'));

-- T03 introduces role, assignment, and reference events. The vocabulary is owned by the
-- domain (ADR-0012), not by a database CHECK; the aggregate type stays free text.
ALTER TABLE events DROP CONSTRAINT IF EXISTS ck_events_aggregate_type;

CREATE INDEX ix_audit_logs_delegation
    ON audit_logs (delegation_id)
    WHERE delegation_id IS NOT NULL;
CREATE INDEX ix_audit_logs_outcome
    ON audit_logs (outcome, occurred_at DESC);
"""

DOWNGRADE = r"""
DROP INDEX IF EXISTS ix_audit_logs_outcome;
DROP INDEX IF EXISTS ix_audit_logs_delegation;
-- The old aggregate-type CHECK is deliberately not restored: it was a business rule in the
-- schema, already removed from SPEC/11, and restoring it would fail if any role/assignment/
-- reference event already exists. A rollback keeps the structural columns intact instead of
-- deleting event history to satisfy an obsolete CHECK.
ALTER TABLE audit_logs DROP CONSTRAINT IF EXISTS ck_audit_logs_outcome;
ALTER TABLE audit_logs
    DROP COLUMN IF EXISTS error_code,
    DROP COLUMN IF EXISTS outcome,
    DROP COLUMN IF EXISTS delegation_id,
    DROP COLUMN IF EXISTS on_behalf_of_user_id,
    DROP COLUMN IF EXISTS actor_role;
"""


def upgrade() -> None:
    """Add the actor context required by AC-06 and denial auditing."""
    op.execute("SET LOCAL lock_timeout = '5s'")
    op.execute(UPGRADE)


def downgrade() -> None:
    """Remove the actor-context columns; the base audit chain remains intact."""
    op.execute("SET LOCAL lock_timeout = '5s'")
    op.execute(DOWNGRADE)
