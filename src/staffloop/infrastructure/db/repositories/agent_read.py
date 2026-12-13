"""Read models for the agent tools; no domain aggregate is loaded for a list page."""

from __future__ import annotations

from datetime import date
from typing import Any
from uuid import UUID

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from staffloop.application.agent_tools.ports import AgentRequestReadModel
from staffloop.application.ports.identity import ApplicationError
from staffloop.infrastructure.db.tables.absences import absence_types, leave_balances
from staffloop.infrastructure.db.tables.requests import approval_policies, requests

SORTS = {
    "created_at": requests.c.created_at,
    "starts_on": requests.c.starts_on,
    "status": requests.c.status,
    "request_no": requests.c.request_no,
}


class SqlAgentRequestReadModel(AgentRequestReadModel):
    """Explicit filtered select; visibility is applied before the limit."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def list_requests(
        self,
        *,
        organization_id: UUID,
        scope: str,
        user_id: UUID,
        subtree_unit_ids: tuple[UUID, ...],
        statuses: tuple[str, ...] | None,
        absence_type_codes: tuple[str, ...] | None,
        from_date: date | None,
        to_date: date | None,
        page: int,
        page_size: int,
        sort: str | None,
    ) -> tuple[list[dict[str, Any]], int]:
        base = (
            select(
                requests.c.id.label("request_id"),
                requests.c.request_type,
                absence_types.c.code.label("absence_type"),
                requests.c.requested_by_user_id,
                requests.c.subject_employee_id,
                requests.c.starts_on,
                requests.c.ends_on,
                requests.c.days_count,
                requests.c.status,
                requests.c.current_approver_user_id,
                approval_policies.c.code.label("policy_code"),
                requests.c.policy_version,
                requests.c.version,
            )
            .select_from(
                requests.outerjoin(
                    absence_types, requests.c.absence_type_id == absence_types.c.id
                ).outerjoin(approval_policies, requests.c.policy_id == approval_policies.c.id)
            )
            .where(requests.c.organization_id == organization_id)
        )
        if scope == "self":
            base = base.where(requests.c.requested_by_user_id == user_id)
        elif scope == "team":
            conditions = [requests.c.requested_by_user_id == user_id]
            if subtree_unit_ids:
                conditions.append(requests.c.org_unit_id.in_(subtree_unit_ids))
            base = base.where(or_(*conditions))
        elif scope != "company":
            raise ApplicationError("validation_failed", status=422)
        if statuses:
            base = base.where(requests.c.status.in_(statuses))
        if absence_type_codes:
            base = base.where(absence_types.c.code.in_(absence_type_codes))
        if from_date is not None:
            base = base.where(or_(requests.c.ends_on.is_(None), requests.c.ends_on >= from_date))
        if to_date is not None:
            base = base.where(or_(requests.c.starts_on.is_(None), requests.c.starts_on <= to_date))
        total = int(
            self._session.execute(select(func.count()).select_from(base.subquery())).scalar_one()
        )
        for raw in (sort or "-created_at").split(","):
            descending = raw.startswith("-")
            column = SORTS.get(raw.lstrip("-"))
            if column is None:
                raise ApplicationError("validation_failed", status=422)
            base = base.order_by(column.desc() if descending else column.asc())
        rows = self._session.execute(base.limit(page_size).offset((page - 1) * page_size)).all()
        items = [_row_to_item(row) for row in rows]
        return items, total

    def employee_balances(
        self,
        *,
        organization_id: UUID,
        employee_id: UUID,
        period_year: int,
    ) -> list[dict[str, Any]]:
        rows = self._session.execute(
            select(
                absence_types.c.code.label("absence_type"),
                leave_balances.c.unit,
                leave_balances.c.entitlement_days,
                leave_balances.c.carried_over_days,
                leave_balances.c.used_days,
                leave_balances.c.pending_days,
                leave_balances.c.adjustment_days,
                leave_balances.c.expires_at,
            )
            .select_from(
                leave_balances.join(
                    absence_types, leave_balances.c.absence_type_id == absence_types.c.id
                )
            )
            .where(
                leave_balances.c.organization_id == organization_id,
                leave_balances.c.employee_id == employee_id,
                leave_balances.c.period_year == period_year,
            )
            .order_by(absence_types.c.code)
        ).all()
        return [
            {
                "absence_type": row._mapping["absence_type"],
                "unit": row._mapping["unit"],
                "entitlement_days": row._mapping["entitlement_days"],
                "carried_over_days": row._mapping["carried_over_days"],
                "used_days": row._mapping["used_days"],
                "pending_days": row._mapping["pending_days"],
                "adjustment_days": row._mapping["adjustment_days"],
                "expires_at": row._mapping["expires_at"],
            }
            for row in rows
        ]


def _row_to_item(row: Any) -> dict[str, Any]:
    values = row._mapping
    starts_on = values["starts_on"]
    ends_on = values["ends_on"]
    return {
        "request_id": str(values["request_id"]),
        "request_type": values["request_type"],
        "absence_type": values["absence_type"],
        "requested_by_user_id": str(values["requested_by_user_id"]),
        "subject_employee_id": str(values["subject_employee_id"]),
        "date_range": (
            {"start_date": starts_on.isoformat(), "end_date": ends_on.isoformat()}
            if starts_on is not None and ends_on is not None
            else None
        ),
        "days_count": float(values["days_count"]) if values["days_count"] is not None else None,
        "status": values["status"],
        "current_approver_user_id": (
            str(values["current_approver_user_id"])
            if values["current_approver_user_id"] is not None
            else None
        ),
        "policy_id": values["policy_code"],
        "policy_version": values["policy_version"],
        "version": values["version"],
    }
