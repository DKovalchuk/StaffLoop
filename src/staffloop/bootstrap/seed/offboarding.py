"""Synthetic notice rules and the seeded resignation case from SPEC/06_SEED.yaml.

The seed is a demo fixture, not a business use case: it writes rows through table
definitions and emits no domain events or audit entries. The seeded case is already in
``notice_running``; advancing the demo clock to 2026-06-22 exercises the T09 scheduler.
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

CREATED_AT = datetime(2025, 12, 1, tzinfo=UTC)


def notice_rule_id(index: int) -> UUID:
    return UUID(f"12000000-0000-4000-8000-{index:012d}")


def compensation_rule_id(index: int) -> UUID:
    return UUID(f"13000000-0000-4000-8000-{index:012d}")


def case_id() -> UUID:
    return UUID("1d000000-0000-4000-8000-000000000001")


def lifecycle_task_id(index: int) -> UUID:
    return UUID(f"1e000000-0000-4000-8000-{index:012d}")


def _instant(value: str) -> datetime:
    return datetime.fromisoformat(value)


_NOTICE_RULES: tuple[dict[str, Any], ...] = (
    {
        "index": 1,
        "code": "NR-RESIGNATION-EMPLOYEE",
        "effect": "resignation",
        "position_kind": "employee",
        "notice_days": 14,
        "notice_unit": "calendar_days",
        "withdrawal_days": 7,
        "legal_basis": "Codul muncii art. 85",
    },
    {
        "index": 2,
        "code": "NR-RESIGNATION-HEAD",
        "effect": "resignation",
        "position_kind": "head_of_unit",
        "notice_days": 1,
        "notice_unit": "calendar_month",
        "withdrawal_days": 7,
        "legal_basis": "Codul muncii art. 85",
    },
    {
        "index": 3,
        "code": "NR-RESIGNATION-DEPUTY",
        "effect": "resignation",
        "position_kind": "deputy",
        "notice_days": 1,
        "notice_unit": "calendar_month",
        "withdrawal_days": 7,
        "legal_basis": "Codul muncii art. 85",
    },
    {
        "index": 4,
        "code": "NR-RESIGNATION-CHIEF-ACCOUNTANT",
        "effect": "resignation",
        "position_kind": "chief_accountant",
        "notice_days": 1,
        "notice_unit": "calendar_month",
        "withdrawal_days": 7,
        "legal_basis": "Codul muncii art. 85",
    },
    {
        "index": 5,
        "code": "NR-PROBATION-FAIL",
        "effect": "probation_fail",
        "position_kind": "employee",
        "notice_days": 0,
        "notice_unit": "calendar_days",
        "withdrawal_days": None,
        "legal_basis": "Codul muncii art. 63(2)",
        "source_ref": "SPEC/03_POLICIES.yaml#legal_defaults.probation",
    },
)

_COMPENSATION_RULES: tuple[dict[str, Any], ...] = (
    {
        "index": 1,
        "code": "CR-UNUSED-LEAVE",
        "method": "unused_leave",
        "absence_type_index": 1,
        "rate_basis": "none",
        "multiplier": Decimal("0.000"),
        "includes_allowances": False,
        "legal_basis": "Codul muncii art. 119(1), 119(2)",
        "source_ref": "SPEC/03_POLICIES.yaml#legal_defaults.compensation",
    },
    {
        "index": 2,
        "code": "CR-PROBATION-NO-SEVERANCE",
        "method": "severance",
        "absence_type_index": None,
        "rate_basis": "none",
        "multiplier": Decimal("0.000"),
        "includes_allowances": False,
        "legal_basis": "Codul muncii art. 63(2)",
        "source_ref": "SPEC/03_POLICIES.yaml#legal_defaults.probation",
    },
)


def notice_rule_rows(organization_id: UUID) -> list[dict[str, Any]]:
    return [
        {
            "id": notice_rule_id(int(spec["index"])),
            "organization_id": organization_id,
            "code": spec["code"],
            "effect": spec["effect"],
            "position_kind": spec["position_kind"],
            "notice_days": spec["notice_days"],
            "notice_unit": spec["notice_unit"],
            "withdrawal_days": spec["withdrawal_days"],
            "legal_basis": spec["legal_basis"],
            "source_ref": "SPEC/03_POLICIES.yaml#legal_defaults.notice",
            "verify": False,
            "effective_from": date(2026, 1, 1),
            "effective_to": None,
            "is_active": True,
            "created_at": CREATED_AT,
            "updated_at": CREATED_AT,
            "version": 0,
        }
        for spec in _NOTICE_RULES
    ]


def compensation_rule_rows(
    organization_id: UUID, *, absence_type_ids: dict[str, UUID]
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for spec in _COMPENSATION_RULES:
        absence_index = spec["absence_type_index"]
        rows.append(
            {
                "id": compensation_rule_id(int(spec["index"])),
                "organization_id": organization_id,
                "code": spec["code"],
                "method": spec["method"],
                "absence_type_id": (
                    absence_type_ids["annual"] if absence_index is not None else None
                ),
                "rate_basis": spec["rate_basis"],
                "multiplier": spec["multiplier"],
                "includes_allowances": spec["includes_allowances"],
                "legal_basis": spec["legal_basis"],
                "source_ref": spec["source_ref"],
                "verify": False,
                "effective_from": date(2026, 1, 1),
                "effective_to": None,
                "is_active": True,
                "created_at": CREATED_AT,
                "updated_at": CREATED_AT,
                "version": 0,
            }
        )
    return rows


def offboarding_case_row(
    organization_id: UUID,
    *,
    employee_ids: dict[int, UUID],
    user_ids: dict[int, UUID],
) -> dict[str, Any]:
    return {
        "id": case_id(),
        "organization_id": organization_id,
        "employee_id": employee_ids[9],
        "case_no": "OFF-2026-001",
        "status": "notice_running",
        "reason": "resignation",
        "initiated_at": _instant("2026-06-08T15:00:00+03:00"),
        "notice_start_date": date(2026, 6, 9),
        "last_working_day": date(2026, 6, 22),
        "termination_date": date(2026, 6, 22),
        "notice_days": 14,
        "notice_basis": "Codul muncii art. 85(1): 14 calendar days",
        "resignation_received_on": date(2026, 6, 8),
        "withdrawal_deadline": date(2026, 6, 15),
        "withdrawal_received_on": None,
        "unused_leave_days": Decimal("25.0"),
        "compensation_amount": None,
        "currency": "MDL",
        "settled_at": None,
        "terminated_at": None,
        "archived_at": None,
        "cancelled_at": None,
        "initiated_by_user_id": user_ids[1],
        "approved_by_user_id": None,
        "created_at": _instant("2026-06-08T15:00:00+03:00"),
        "updated_at": _instant("2026-06-08T15:00:00+03:00"),
        "version": 0,
    }


_TASKS: tuple[dict[str, Any], ...] = (
    {
        "index": 1,
        "task_type": "handover",
        "title": "Hand over active dossier cases",
        "assigned_user": 4,
        "status": "in_progress",
        "due_at": "2026-06-19T18:00:00+03:00",
        "sequence": 10,
        "description": "Handover notes and open client cases go to the senior document specialist.",
    },
    {
        "index": 2,
        "task_type": "access_revocation",
        "title": "Revoke email, dossier system and agent tokens",
        "assigned_user": 1,
        "status": "pending",
        "due_at": "2026-06-22T23:59:00+03:00",
        "sequence": 20,
        "description": "Revocation is due on the last working day at the end of the business day.",
    },
    {
        "index": 3,
        "task_type": "exit_interview",
        "title": "Exit interview",
        "assigned_user": 1,
        "status": "pending",
        "due_at": "2026-06-19T17:00:00+03:00",
        "sequence": 30,
        "description": None,
    },
    {
        "index": 4,
        "task_type": "payroll",
        "title": "Final settlement and unused leave days",
        "assigned_user": 12,
        "status": "pending",
        "due_at": "2026-06-23T12:00:00+03:00",
        "sequence": 40,
        "description": "Days are computed by StaffLoop; monetary calculation is out of scope.",
    },
    {
        "index": 5,
        "task_type": "asset_return",
        "title": "Return badge, laptop and office keys",
        "assigned_user": 3,
        "status": "pending",
        "due_at": "2026-06-22T17:00:00+03:00",
        "sequence": 50,
        "description": None,
    },
    {
        "index": 6,
        "task_type": "other",
        "title": "Cancel or reassign pending requests",
        "assigned_user": 1,
        "status": "done",
        "due_at": "2026-06-09T18:00:00+03:00",
        "sequence": 5,
        "description": "One approved request was cancelled; no open request remained.",
        "completed_at": "2026-06-09T10:00:00+03:00",
        "completed_by_user": 1,
    },
)


def lifecycle_task_rows(
    organization_id: UUID,
    *,
    employee_ids: dict[int, UUID],
    user_ids: dict[int, UUID],
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for spec in _TASKS:
        rows.append(
            {
                "id": lifecycle_task_id(int(spec["index"])),
                "organization_id": organization_id,
                "employee_id": employee_ids[9],
                "offboarding_case_id": case_id(),
                "task_type": spec["task_type"],
                "title": spec["title"],
                "description": spec["description"],
                "assigned_user_id": user_ids[int(spec["assigned_user"])],
                "status": spec["status"],
                "due_at": _instant(str(spec["due_at"])),
                "completed_at": (
                    _instant(str(spec["completed_at"])) if spec.get("completed_at") else None
                ),
                "completed_by_user_id": (
                    user_ids[int(spec["completed_by_user"])]
                    if spec.get("completed_by_user")
                    else None
                ),
                "sequence": spec["sequence"],
                "blocked_reason": None,
                "created_at": _instant("2026-06-08T15:05:00+03:00"),
                "updated_at": _instant(
                    str(spec.get("completed_at") or "2026-06-08T15:05:00+03:00")
                ),
                "version": 0,
            }
        )
    return rows
