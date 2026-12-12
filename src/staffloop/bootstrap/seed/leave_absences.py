"""Synthetic absences from SPEC/06_SEED.yaml, including the HR maternity anchor."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Any
from uuid import UUID

from staffloop.domain.absences.absence_type import AbsenceCode


def absence_id(index: int) -> UUID:
    return UUID(f"16000000-0000-4000-8000-{index:012d}")


_COVERAGE = {
    1: {
        "required_staff": 2,
        "present_staff": 1,
        "conflict_dates": ["2026-07-22"],
        "severity": "hard",
        "exception": "manager_approved",
    },
    2: {
        "required_staff": 2,
        "present_staff": 2,
        "conflict_dates": [],
        "severity": "hard",
    },
    3: {
        "required_staff": 2,
        "min_present_staff": 2,
        "conflict_dates": [],
        "severity": "hard",
    },
    4: {
        "required_staff": 1,
        "min_present_staff": 1,
        "conflict_dates": [],
        "severity": "soft",
    },
    5: {
        "required_staff": 2,
        "present_staff": 2,
        "conflict_dates": [],
        "severity": "hard",
    },
}

# (index, employee, type, request, status, start, end, days, working days, recorded_by, recorded_at)
# fmt: off
_ABSENCE_ROWS = (
    (1, 6, AbsenceCode.ANNUAL, 1, "planned", date(2026, 7, 20), date(2026, 7, 24), "5.00", "5.00", None, None),
    (2, 9, AbsenceCode.ANNUAL, 3, "planned", date(2026, 7, 6), date(2026, 7, 8), "3.00", "3.00", None, None),
    (3, 8, AbsenceCode.SICK, 4, "active", date(2026, 6, 12), date(2026, 6, 16), "5.00", "3.00", 8, datetime(2026, 6, 12, 8, 12, tzinfo=timezone(timedelta(hours=3)))),
    (4, 2, AbsenceCode.MATERNITY, 6, "active", date(2026, 4, 2), date(2026, 8, 5), "126.00", "86.00", 2, datetime(2026, 3, 11, 10, 5, tzinfo=timezone(timedelta(hours=3)))),
    (5, 8, AbsenceCode.ANNUAL, 10, "planned", date(2026, 7, 21), date(2026, 7, 22), "2.00", "2.00", None, None),
)
# fmt: on

_PAY_SPLIT = {
    "episode_days": 5,
    "employer_days": 5,
    "cnas_days": 0,
    "employer_days_used_before": 0,
    "employer_cap_days_per_year": 15,
    "payer_after_cap": "CNAS",
    "rule": "sick_pay_split",
}


def leave_absence_rows(
    organization_id: UUID,
    *,
    employee_ids: dict[int, UUID],
    absence_type_ids: dict[str, UUID],
    request_ids: dict[int, UUID],
    user_ids: dict[int, UUID],
    document_id: UUID,
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for (
        index,
        employee_index,
        type_code,
        request_index,
        status,
        starts_on,
        ends_on,
        days,
        working_days,
        recorded_by,
        recorded_at,
    ) in _ABSENCE_ROWS:
        rows.append(
            {
                "id": absence_id(index),
                "organization_id": organization_id,
                "employee_id": employee_ids[employee_index],
                "absence_type_id": absence_type_ids[type_code.value],
                "request_id": request_ids[request_index],
                "status": status,
                "starts_on": starts_on,
                "ends_on": ends_on,
                "unit": "calendar_days",
                "days_count": Decimal(days),
                "working_days_count": Decimal(working_days),
                "hours_count": Decimal("0.00"),
                "document_id": document_id if index == 4 else None,
                "pay_split": dict(_PAY_SPLIT) if index == 3 else None,
                "coverage_snapshot": dict(_COVERAGE[index]),
                "coverage_alert": False,
                "recorded_by_user_id": (user_ids[recorded_by] if recorded_by is not None else None),
                "recorded_at": recorded_at,
                "created_at": datetime(
                    starts_on.year,
                    starts_on.month,
                    starts_on.day,
                    tzinfo=timezone(timedelta(hours=3)),
                ),
                "updated_at": datetime(
                    starts_on.year,
                    starts_on.month,
                    starts_on.day,
                    tzinfo=timezone(timedelta(hours=3)),
                ),
                "version": 0,
            }
        )
    return rows
