"""Writable demo-state control row and automation/human ledger (T07 P16)."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import select, text, update
from sqlalchemy.orm import Session

from staffloop.application.administration.demo_ports import (
    DemoClockState,
    DemoLedgerCounters,
    DemoLedgerEntry,
    DemoLedgerView,
)
from staffloop.domain.platform.demo import DEMO_STATE_ID
from staffloop.infrastructure.db.tables.platform import demo_state


class SqlDemoStateRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def state(self, *, now: datetime) -> DemoClockState:
        row = self._session.execute(
            select(demo_state.c.clock_instant, demo_state.c.clock_frozen).where(
                demo_state.c.id == DEMO_STATE_ID
            )
        ).one()
        instant: datetime = row.clock_instant
        offset = int((instant.astimezone(UTC) - now.astimezone(UTC)).total_seconds())
        return DemoClockState(now=instant, virtual=bool(row.clock_frozen), offset_seconds=offset)

    def set_clock(self, *, instant: datetime, now: datetime) -> DemoClockState:
        self._session.execute(
            update(demo_state)
            .where(demo_state.c.id == DEMO_STATE_ID)
            .values(
                clock_instant=instant,
                clock_frozen=True,
                version=demo_state.c.version + 1,
                updated_at=now,
            )
        )
        self._session.flush()
        return self.state(now=now)

    def ledger(self, *, now: datetime) -> DemoLedgerView:
        automation = int(
            self._session.execute(
                text(
                    "SELECT COUNT(*) FROM decision_traces "
                    "WHERE outcome IN ('auto_approve', 'record_only')"
                )
            ).scalar_one()
            or 0
        )
        human = int(
            self._session.execute(
                text(
                    "SELECT COUNT(*) FROM audit_logs WHERE action IN "
                    "('request.approve', 'request.reject', 'request.veto') "
                    "AND outcome = 'success'"
                )
            ).scalar_one()
            or 0
        )
        touches = int(
            self._session.execute(
                text(
                    "SELECT COUNT(*) FROM audit_logs WHERE actor_type = 'user' "
                    "AND outcome = 'success' AND action NOT LIKE '%read%' "
                    "AND action NOT IN ('login', 'login_demo', 'logout', 'session_use', "
                    "'request.authorize')"
                )
            ).scalar_one()
            or 0
        )
        rows = self._session.execute(
            text(
                """
                SELECT occurred_at, entity_type, actor_type, action, outcome, entity_id
                FROM audit_logs
                WHERE action NOT LIKE '%read%'
                  AND action NOT IN ('login', 'login_demo', 'logout', 'session_use')
                ORDER BY occurred_at DESC, chain_seq DESC
                LIMIT 10
                """
            )
        ).all()
        entries = tuple(
            DemoLedgerEntry(
                at=row.occurred_at,
                flow=row.entity_type,
                actor_type="machine" if row.actor_type == "system" else "human",
                action=row.action,
                outcome=row.outcome,
                request_id=row.entity_id if row.entity_type == "request" else None,
            )
            for row in rows
        )
        counters = DemoLedgerCounters(
            automation_decisions=automation,
            human_decisions=human,
            human_touches=touches,
            estimated_hr_hours_saved=float(Decimal(automation) * Decimal("0.25")),
        )
        return DemoLedgerView(generated_at=now, counters=counters, entries=entries)
