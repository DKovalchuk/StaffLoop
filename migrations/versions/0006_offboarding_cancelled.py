"""schema v6: a withdrawn resignation cancels the offboarding case

AC-05 requires a resignation withdrawn inside art. 85's seven-day window to cancel the
offboarding case. The canonical status list had no ``cancelled`` state and the table had no
instant for it, so this revision adds ``offboarding_cases.cancelled_at``; the status value is
owned by the domain, not by a database CHECK.

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-13
"""

from __future__ import annotations

from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None

UPGRADE = r"""
ALTER TABLE offboarding_cases ADD COLUMN cancelled_at timestamptz;

COMMENT ON COLUMN offboarding_cases.cancelled_at IS
    'Set when a resignation is withdrawn on or before the art. 85 deadline; the case status is cancelled.';
"""

DOWNGRADE = r"""
ALTER TABLE offboarding_cases DROP COLUMN IF EXISTS cancelled_at;
"""


def upgrade() -> None:
    """Add the withdrawal instant required by AC-05."""
    op.execute("SET LOCAL lock_timeout = '3s'")
    op.execute(UPGRADE)


def downgrade() -> None:
    """Remove the withdrawal instant (no stored business state is reinterpreted)."""
    op.execute("SET LOCAL lock_timeout = '3s'")
    op.execute(DOWNGRADE)
