"""Append-only DecisionTrace repository."""

from __future__ import annotations

from collections.abc import Mapping
from uuid import UUID

from sqlalchemy import insert, select
from sqlalchemy.orm import Session

from staffloop.domain.policy.trace import DecisionTrace
from staffloop.infrastructure.db.mappers.request import trace_row_to_payload, trace_to_row
from staffloop.infrastructure.db.tables.requests import approval_policies, decision_traces


class SqlDecisionTraceRepository:
    """Persist and read DecisionTrace payloads; updates and deletes are never exposed."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def add(
        self,
        trace: DecisionTrace,
        *,
        organization_id: UUID,
        policy_row_id: UUID,
        actor_user_id: UUID | None,
        correlation_id: UUID | None,
    ) -> UUID:
        row = trace_to_row(
            trace,
            organization_id=organization_id,
            policy_row_id=policy_row_id,
            actor_user_id=actor_user_id,
            correlation_id=correlation_id,
        )
        self._session.execute(insert(decision_traces).values(**row))
        self._session.flush()
        return trace.trace_id

    def latest_for_request(self, request_id: UUID) -> Mapping[str, object] | None:
        rows = self.list_for_request(request_id)
        return rows[0] if rows else None

    def list_for_request(self, request_id: UUID) -> tuple[Mapping[str, object], ...]:
        rows = self._session.execute(
            select(*decision_traces.c, approval_policies.c.code)
            .select_from(decision_traces)
            .join(
                approval_policies,
                approval_policies.c.id == decision_traces.c.policy_id,
            )
            .where(decision_traces.c.request_id == request_id)
            .order_by(decision_traces.c.evaluated_at.desc(), decision_traces.c.id.desc())
        ).all()
        return tuple(trace_row_to_payload(row, policy_code=row.code) for row in rows)
