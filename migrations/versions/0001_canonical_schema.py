"""canonical schema from SPEC/11_DATA_MODEL.sql

Revision ID: 0001
Revises:
Create Date: 2026-12-12
"""

from __future__ import annotations

from pathlib import Path

from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

_SQL = Path(__file__).resolve().parents[1] / "sql" / "0001_canonical_schema.sql"

# Reverse dependency order is irrelevant with CASCADE; the list keeps the intent explicit.
_TABLES = (
    "dead_letter_events",
    "outbox_events",
    "idempotency_keys",
    "demo_state",
    "agent_tokens",
    "payroll_export_rows",
    "audit_logs",
    "events",
    "notifications",
    "documents",
    "document_templates",
    "lifecycle_tasks",
    "offboarding_cases",
    "offers",
    "scorecards",
    "interviews",
    "candidates",
    "requisitions",
    "decision_traces",
    "absences",
    "approvals",
    "requests",
    "compensation_rules",
    "notice_rules",
    "policy_rules",
    "approval_policies",
    "blackout_periods",
    "coverage_requirements",
    "leave_balances",
    "accrual_rules",
    "absence_types",
    "holiday_calendars",
    "delegation_rules",
    "employment_contracts",
    "employees",
    "users",
    "people",
    "positions",
    "work_schedules",
    "org_units",
    "organizations",
)


def upgrade() -> None:
    """Create every canonical table, index, trigger, and function."""
    op.execute("SET LOCAL lock_timeout = '5s'")
    op.execute(_SQL.read_text(encoding="utf-8"))


def downgrade() -> None:
    """Drop the initial schema and its append-only guard function."""
    op.execute("SET LOCAL lock_timeout = '5s'")
    op.execute("DROP TABLE IF EXISTS " + ", ".join(_TABLES) + " CASCADE")
    op.execute("DROP FUNCTION IF EXISTS staffloop_reject_mutation()")
