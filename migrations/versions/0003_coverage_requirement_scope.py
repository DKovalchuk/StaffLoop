"""schema v3: coverage requirement scope fields

Adds the fields the availability engine consumes from ``coverage_requirements``:
``applies_on`` (working days or all days), an optional ISO weekday override and the
``includes_holidays`` switch. This is the persistence counterpart of SPEC/14 §3.4/§7.

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-12
"""

from __future__ import annotations

from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

UPGRADE = r"""
ALTER TABLE coverage_requirements
    ADD COLUMN applies_on text NOT NULL DEFAULT 'working_days',
    ADD COLUMN days_of_week jsonb,
    ADD COLUMN includes_holidays boolean NOT NULL DEFAULT false;

COMMENT ON COLUMN coverage_requirements.applies_on IS
    'working_days (Mon-Fri by default) or all_days; SPEC/14_AVAILABILITY.md section 7.';
COMMENT ON COLUMN coverage_requirements.days_of_week IS
    'Optional ISO weekday override (1=Mon .. 7=Sun); empty derives from applies_on.';
COMMENT ON COLUMN coverage_requirements.includes_holidays IS
    'True when the requirement also covers public holidays; default false.';
"""

DOWNGRADE = r"""
ALTER TABLE coverage_requirements
    DROP COLUMN IF EXISTS includes_holidays,
    DROP COLUMN IF EXISTS days_of_week,
    DROP COLUMN IF EXISTS applies_on;
"""


def upgrade() -> None:
    """Add the coverage requirement scope fields (metadata-only defaults)."""
    op.execute("SET LOCAL lock_timeout = '3s'")
    op.execute(UPGRADE)


def downgrade() -> None:
    """Remove the coverage requirement scope fields."""
    op.execute("SET LOCAL lock_timeout = '3s'")
    op.execute(DOWNGRADE)
