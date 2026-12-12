"""schema v5: hire contract gaps (requisition target start, offer term dates)

The hiring contracts carried fields the canonical tables could not store: a requisition
``target_start_date`` (SPEC/04 RequisitionCreateRequest, P08a wizard) and an offer
``end_date`` / ``work_schedule_id`` (a fixed-term offer needs the contract end date and the
schedule that becomes the employee schedule). This revision adds the columns, backfills the
requisition date from the recorded open date, and enforces NOT NULL where new rows always
carry a value.

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-12
"""

from __future__ import annotations

from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None

UPGRADE = r"""
ALTER TABLE requisitions ADD COLUMN target_start_date date;

UPDATE requisitions
SET target_start_date = COALESCE(opened_at::date, created_at::date)
WHERE target_start_date IS NULL;

ALTER TABLE requisitions ALTER COLUMN target_start_date SET NOT NULL;

ALTER TABLE offers ADD COLUMN end_date date;
ALTER TABLE offers ADD COLUMN work_schedule_id uuid REFERENCES work_schedules (id) ON DELETE RESTRICT;
ALTER TABLE offers ALTER COLUMN work_schedule_id SET NOT NULL;

COMMENT ON COLUMN requisitions.target_start_date IS
    'Requested start date for the approved hire; SPEC/04 RequisitionCreateRequest.';
COMMENT ON COLUMN offers.end_date IS
    'Contract end date for a fixed-term offer; null for an indefinite offer.';
COMMENT ON COLUMN offers.work_schedule_id IS
    'Schedule assigned to the employee on acceptance; SPEC/04 OfferCreateRequest.';

-- The public acceptance endpoint looks the offer up by the hashed token; a unique partial
-- index makes that lookup indexed and makes token collisions a database error.
CREATE UNIQUE INDEX uq_offers_token_hash
    ON offers (acceptance_token_hash)
    WHERE acceptance_token_hash IS NOT NULL;
"""

DOWNGRADE = r"""
DROP INDEX IF EXISTS uq_offers_token_hash;
ALTER TABLE offers DROP COLUMN IF EXISTS work_schedule_id;
ALTER TABLE offers DROP COLUMN IF EXISTS end_date;
ALTER TABLE requisitions DROP COLUMN IF EXISTS target_start_date;
"""


def upgrade() -> None:
    """Add the requisition target start date with a deterministic backfill."""
    op.execute("SET LOCAL lock_timeout = '3s'")
    op.execute(UPGRADE)


def downgrade() -> None:
    """Remove the requisition target start date."""
    op.execute("SET LOCAL lock_timeout = '3s'")
    op.execute(DOWNGRADE)
