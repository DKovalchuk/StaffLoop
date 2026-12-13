"""Synthetic approval policy, requests and approvals from SPEC/06_SEED.yaml.

Policy rules are owned by T05; this slice seeds the policy version row that requests
reference, plus the eleven requests and four approval steps of the demo scenario.
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from staffloop.domain.absences.absence_type import AbsenceCode
from staffloop.domain.policy.ast import to_mapping
from staffloop.infrastructure.policy.files import load_policy_documents

CREATED_AT = datetime(2025, 12, 1, tzinfo=UTC)
POLICY_ID = UUID("0f000000-0000-4000-8000-000000000001")


def request_id(index: int) -> UUID:
    return UUID(f"14000000-0000-4000-8000-{index:012d}")


def approval_id(index: int) -> UUID:
    return UUID(f"15000000-0000-4000-8000-{index:012d}")


def policy_row(organization_id: UUID) -> dict[str, Any]:
    return {
        "id": POLICY_ID,
        "organization_id": organization_id,
        "code": "leave_approval",
        "name": "Leave approval policy v1",
        "domain": "leave",
        "version_no": 1,
        "effective_from": date(2026, 1, 1),
        "effective_to": None,
        "published_at": datetime.fromisoformat("2026-01-05T10:00:00+02:00"),
        "superseded_at": None,
        "legal_basis": "Codul muncii art. 115(6): leave is granted by employer order",
        "source_ref": "config/policies/leave_approval_v1.yaml",
        "verify": False,
        "pending_reform": False,
        "description": (
            "Deterministic routing for annual, unpaid, maternity, parental and time-off "
            "requests; sick leave is recorded without approval."
        ),
        "created_at": CREATED_AT,
        "updated_at": CREATED_AT,
        "version": 0,
    }


# fmt: off
_REQUEST_ROWS: tuple[dict[str, Any], ...] = (
    {"no": 1, "employee": 6, "user": 6, "unit": "DOCS", "type": AbsenceCode.ANNUAL, "start": "2026-07-20", "end": "2026-07-24", "days": "5.00", "status": "materialized", "created": "2026-06-02T10:00:00+03:00", "updated": "2026-06-03T11:31:00+03:00", "submitted": "2026-06-02T10:00:00+03:00", "decided": "2026-06-03T11:30:00+03:00", "materialized": "2026-06-03T11:31:00+03:00", "reason": "Family trip", "note": "Approved by the manager as a coverage exception for 2026-07-22; the client coordinators cover the desk that day."},
    {"no": 2, "employee": 5, "user": 5, "unit": "DOCS", "type": AbsenceCode.ANNUAL, "start": "2026-07-20", "end": "2026-07-28", "days": "9.00", "status": "pending_manager", "created": "2026-06-12T09:30:00+03:00", "updated": "2026-06-12T09:30:00+03:00", "submitted": "2026-06-12T09:30:00+03:00", "approver": 4, "reason": "Summer vacation with family"},
    {"no": 3, "employee": 9, "user": 9, "unit": "DOCS", "type": AbsenceCode.ANNUAL, "start": "2026-07-06", "end": "2026-07-08", "days": "3.00", "status": "materialized", "created": "2026-06-03T09:00:00+03:00", "updated": "2026-06-03T09:01:00+03:00", "submitted": "2026-06-03T09:00:00+03:00", "decided": "2026-06-03T09:00:00+03:00", "materialized": "2026-06-03T09:01:00+03:00", "reason": "Wedding of a close friend"},
    {"no": 4, "employee": 8, "user": 8, "unit": "DOCS", "type": AbsenceCode.SICK, "start": "2026-06-12", "end": "2026-06-16", "days": "5.00", "status": "recorded", "created": "2026-06-12T08:10:00+03:00", "updated": "2026-06-12T08:12:00+03:00", "submitted": "2026-06-12T08:10:00+03:00", "decided": "2026-06-12T08:12:00+03:00", "materialized": "2026-06-12T08:12:00+03:00", "reason": "Sick leave; medical certificate received by HR.", "note": "Recorded without approval; employer and CNAS split stored on the absence."},
    {"no": 5, "employee": 3, "user": 3, "unit": "HRADM", "type": AbsenceCode.ANNUAL, "start": "2026-08-03", "end": "2026-08-14", "days": "12.00", "status": "pending_director", "created": "2026-06-10T14:20:00+03:00", "updated": "2026-06-10T14:20:00+03:00", "submitted": "2026-06-10T14:20:00+03:00", "approver": 1, "reason": "Annual leave", "note": "Routed to the director: the HR manager is inactive and her leave rights are delegated."},
    {"no": 6, "employee": 2, "user": 2, "unit": "HRADM", "type": AbsenceCode.MATERNITY, "start": "2026-04-02", "end": "2026-08-05", "days": "126.00", "status": "materialized", "created": "2026-03-10T09:00:00+03:00", "updated": "2026-03-11T10:05:00+03:00", "submitted": "2026-03-10T09:00:00+03:00", "decided": "2026-03-11T10:00:00+03:00", "materialized": "2026-03-11T10:05:00+03:00", "reason": "Maternity leave per medical certificate (126 calendar days).", "note": "Approved by director order ORD-2026-0041."},
    {"no": 7, "employee": 10, "user": 10, "unit": "DOCS", "type": AbsenceCode.PARENTAL_PAID, "start": "2026-09-01", "end": "2026-12-31", "days": "122.00", "status": "needs_doc", "created": "2026-06-14T11:00:00+03:00", "updated": "2026-06-14T11:00:00+03:00", "submitted": "2026-06-14T11:00:00+03:00", "reason": "Parental leave until the child reaches three; birth certificate pending."},
    {"no": 8, "employee": 9, "user": 9, "unit": "DOCS", "type": AbsenceCode.ANNUAL, "start": "2026-08-17", "end": "2026-08-19", "days": "3.00", "status": "cancelled", "created": "2026-06-01T10:00:00+03:00", "updated": "2026-06-09T16:00:00+03:00", "submitted": "2026-06-01T10:00:00+03:00", "decided": "2026-06-01T10:00:00+03:00", "cancelled": "2026-06-09T16:00:00+03:00", "reason": "Annual leave", "note": "Cancelled automatically by offboarding OFF-2026-001 on 2026-06-09; no absence was created."},
    {"no": 9, "employee": 10, "user": 10, "unit": "DOCS", "type": AbsenceCode.ANNUAL, "start": "2026-06-01", "end": "2026-06-03", "days": "2.00", "status": "vetoed", "created": "2026-05-28T14:00:00+03:00", "updated": "2026-05-28T17:20:00+03:00", "submitted": "2026-05-28T14:00:00+03:00", "decided": "2026-05-28T14:00:00+03:00", "vetoed": "2026-05-28T17:20:00+03:00", "veto_until": "2026-05-29T14:00:00+03:00", "reason": "Long weekend", "note": "Vetoed by the director inside the 24 hour window: coverage risk around the 1 June public holiday."},
    {"no": 10, "employee": 8, "user": 8, "unit": "DOCS", "type": AbsenceCode.ANNUAL, "start": "2026-07-21", "end": "2026-07-22", "days": "2.00", "status": "materialized", "created": "2026-05-15T09:00:00+03:00", "updated": "2026-05-15T09:01:00+03:00", "submitted": "2026-05-15T09:00:00+03:00", "decided": "2026-05-15T09:00:00+03:00", "materialized": "2026-05-15T09:01:00+03:00", "reason": "Personal errand"},
    {"no": 11, "employee": 10, "user": 10, "unit": "DOCS", "type": AbsenceCode.ANNUAL, "start": "2026-10-05", "end": "2026-10-07", "days": "3.00", "status": "draft", "created": "2026-06-14T15:00:00+03:00", "updated": "2026-06-14T15:00:00+03:00", "reason": "Planning autumn leave"},
)
# fmt: on


def _timestamp(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value) if value is not None else None


def request_rows(
    organization_id: UUID,
    *,
    employee_ids: dict[int, UUID],
    user_ids: dict[int, UUID],
    unit_ids: dict[str, UUID],
    absence_type_ids: dict[str, UUID],
    policy_id: UUID,
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for spec in _REQUEST_ROWS:
        index = int(spec["no"])
        rows.append(
            {
                "id": request_id(index),
                "organization_id": organization_id,
                "request_no": f"REQ-2026-{index:04d}",
                "request_type": "absence",
                "absence_type_id": absence_type_ids[spec["type"].value],
                "subject_employee_id": employee_ids[int(spec["employee"])],
                "requested_by_user_id": user_ids[int(spec["user"])],
                "created_by_user_id": user_ids[int(spec["user"])],
                "org_unit_id": unit_ids[str(spec["unit"])],
                "starts_on": date.fromisoformat(str(spec["start"])),
                "ends_on": date.fromisoformat(str(spec["end"])),
                "unit": "calendar_days",
                "days_count": Decimal(str(spec["days"])),
                "status": spec["status"],
                "policy_id": policy_id,
                "policy_version": 1,
                "current_approver_user_id": (
                    user_ids[int(spec["approver"])] if "approver" in spec else None
                ),
                "submitted_at": _timestamp(spec.get("submitted")),
                "decided_at": _timestamp(spec.get("decided")),
                "materialized_at": _timestamp(spec.get("materialized")),
                "cancelled_at": _timestamp(spec.get("cancelled")),
                "vetoed_at": _timestamp(spec.get("vetoed")),
                "veto_until": _timestamp(spec.get("veto_until")),
                "reason": spec.get("reason"),
                "decision_note": spec.get("note"),
                "created_at": _timestamp(spec["created"]),
                "updated_at": _timestamp(spec["updated"]),
                "version": 0,
            }
        )
    return rows


# fmt: off
_APPROVAL_ROWS: tuple[dict[str, Any], ...] = (
    {"no": 1, "request": 1, "approver": 4, "status": "approved", "decided": "2026-06-03T11:30:00+03:00", "comment": "Approved as a coverage exception; client coordinators cover 2026-07-22."},
    {"no": 2, "request": 2, "approver": 4, "status": "pending"},
    {"no": 3, "request": 5, "approver": 1, "status": "pending", "delegated_from": 2, "comment": "Acting under the HR to director delegation DEL-2026-001."},
    {"no": 4, "request": 6, "approver": 1, "status": "approved", "decided": "2026-03-11T10:00:00+03:00", "comment": "Approved by employer order ORD-2026-0041."},
)
# fmt: on


def approval_rows(
    user_ids: dict[int, UUID],
    request_ids: dict[int, UUID],
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for spec in _APPROVAL_ROWS:
        index = int(spec["no"])
        rows.append(
            {
                "id": approval_id(index),
                "request_id": request_ids[int(spec["request"])],
                "step_no": 1,
                "approver_user_id": user_ids[int(spec["approver"])],
                "delegated_from_user_id": (
                    user_ids[int(spec["delegated_from"])] if "delegated_from" in spec else None
                ),
                "is_fallback": False,
                "status": spec["status"],
                "decided_at": _timestamp(spec.get("decided")),
                "comment": spec.get("comment"),
                "created_at": datetime(2026, 6, 1, tzinfo=UTC),
                "updated_at": datetime(2026, 6, 1, tzinfo=UTC),
                "version": 0,
            }
        )
    return rows


def policy_rule_id(index: int) -> UUID:
    return UUID(f"10000000-0000-4000-8000-{index:012d}")


def policy_rule_rows(policy_id: UUID) -> list[dict[str, Any]]:
    """Persist the executable v1 rule catalogue from the config source of truth."""
    document = next(
        item
        for item in load_policy_documents()
        if item.policy_id == "leave_approval" and item.version == 1
    )
    rows: list[dict[str, Any]] = []
    for index, rule in enumerate(document.rules_by_priority, start=1):
        rows.append(
            {
                "id": policy_rule_id(index),
                "approval_policy_id": policy_id,
                "code": rule.id,
                "priority": rule.priority,
                "condition": to_mapping(rule.when) if rule.when is not None else {},
                "outcome": rule.outcome.value,
                "reason_code": rule.reason_code,
                "explanation_key": f"policy.reason.{rule.reason_code.lower()}",
                "stop_processing": True,
                "is_fallback": rule.is_fallback,
                "created_at": CREATED_AT,
                "updated_at": CREATED_AT,
                "version": 0,
            }
        )
    return rows
