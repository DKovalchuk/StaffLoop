"""Synthetic leave balances, coverage requirements and blackout windows from SPEC/06_SEED.yaml."""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from staffloop.domain.absences.absence_type import AbsenceCode

CREATED_AT = datetime(2025, 12, 1, tzinfo=UTC)

ANNUAL_ENTITLEMENT = Decimal("28.00")
MATERNITY_ENTITLEMENT = Decimal("126.00")
UNPAID_ENTITLEMENT = Decimal("120.00")


def balance_id(index: int) -> UUID:
    return UUID(f"0c000000-0000-4000-8000-{index:012d}")


def coverage_requirement_id(index: int) -> UUID:
    return UUID(f"0d000000-0000-4000-8000-{index:012d}")


def blackout_period_id(index: int) -> UUID:
    return UUID(f"0e000000-0000-4000-8000-{index:012d}")


# (index, employee index, absence-type code, used days, pending days)
# fmt: off
_BALANCE_ROWS: tuple[tuple[int, int, AbsenceCode, str, str], ...] = (
    (1, 6, AbsenceCode.ANNUAL, "5.00", "0.00"),
    (2, 2, AbsenceCode.ANNUAL, "3.00", "0.00"),
    (3, 3, AbsenceCode.ANNUAL, "2.00", "12.00"),
    (4, 4, AbsenceCode.ANNUAL, "5.00", "0.00"),
    (5, 5, AbsenceCode.ANNUAL, "8.00", "9.00"),
    (6, 1, AbsenceCode.ANNUAL, "6.00", "0.00"),
    (7, 7, AbsenceCode.ANNUAL, "4.00", "0.00"),
    (8, 8, AbsenceCode.ANNUAL, "2.00", "0.00"),
    (9, 9, AbsenceCode.ANNUAL, "3.00", "0.00"),
    (10, 10, AbsenceCode.ANNUAL, "2.00", "0.00"),
    (11, 11, AbsenceCode.ANNUAL, "7.00", "0.00"),
    (12, 12, AbsenceCode.ANNUAL, "9.00", "0.00"),
    (13, 13, AbsenceCode.ANNUAL, "1.00", "0.00"),
    (14, 2, AbsenceCode.MATERNITY, "126.00", "0.00"),
    (15, 5, AbsenceCode.UNPAID, "0.00", "0.00"),
)
# fmt: on

_ENTITLEMENTS: dict[AbsenceCode, Decimal] = {
    AbsenceCode.ANNUAL: ANNUAL_ENTITLEMENT,
    AbsenceCode.MATERNITY: MATERNITY_ENTITLEMENT,
    AbsenceCode.UNPAID: UNPAID_ENTITLEMENT,
}


def leave_balance_rows(
    organization_id: UUID,
    *,
    employee_ids: dict[int, UUID],
    absence_type_ids: dict[str, UUID],
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for index, employee_index, type_code, used, pending in _BALANCE_ROWS:
        rows.append(
            {
                "id": balance_id(index),
                "organization_id": organization_id,
                "employee_id": employee_ids[employee_index],
                "absence_type_id": absence_type_ids[type_code.value],
                "period_year": 2026,
                "unit": "calendar_days",
                "entitlement_days": _ENTITLEMENTS[type_code],
                "carried_over_days": Decimal("0.00"),
                "used_days": Decimal(used),
                "pending_days": Decimal(pending),
                "adjustment_days": Decimal("0.00"),
                "expires_at": None,
                "created_at": CREATED_AT,
                "updated_at": CREATED_AT,
                "version": 0,
            }
        )
    return rows


# (index, unit code, code, name, scope, applies_to_role, minimum staff, severity)
# fmt: off
_COVERAGE_ROWS: tuple[tuple[int, str, str, str, str, str | None, int, str], ...] = (
    (1, "DOCS", "COV-DOCS-SPEC", "Two document specialists per working day", "role", "document_specialist", 2, "hard"),
    (2, "DOCS", "COV-DOCS-COORD", "One client coordinator per working day", "role", "client_coordinator", 1, "hard"),
    (3, "FIN", "COV-FIN", "One finance employee per working day", "role", "finance", 1, "hard"),
    (4, "HRADM", "COV-HRADM", "One HR and admin employee per working day", "org_unit", None, 1, "soft"),
)
# fmt: on


def coverage_requirement_rows(
    organization_id: UUID,
    *,
    unit_ids: dict[str, UUID],
) -> list[dict[str, Any]]:
    return [
        {
            "id": coverage_requirement_id(index),
            "organization_id": organization_id,
            "org_unit_id": unit_ids[unit_code],
            "code": code,
            "name": name,
            "scope": scope,
            "applies_to_role": applies_to_role,
            "minimum_staff": minimum_staff,
            "minimum_fte": Decimal("0.00"),
            "max_concurrent_absence": None,
            "severity": severity,
            "is_active": True,
            "effective_from": date(2026, 1, 1),
            "effective_to": None,
            "created_at": CREATED_AT,
            "updated_at": CREATED_AT,
            "version": 0,
        }
        for index, unit_code, code, name, scope, applies_to_role, minimum_staff, severity in (
            _COVERAGE_ROWS
        )
    ]


# (index, unit code or None, code, name, starts_on, ends_on, reason, affects, creator index)
# fmt: off
_BLACKOUT_ROWS: tuple[tuple[int, str | None, str, str, date, date, str, tuple[str, ...], int], ...] = (
    (1, None, "BO-2026-YEAREND", "Year-end dossier peak", date(2026, 12, 21), date(2027, 1, 10), "Peak dossier submission window; annual leave needs manager approval", ("annual", "time_off"), 1),
    (2, "DOCS", "BO-2026-AUDITPEAK", "Document Services audit peak", date(2026, 9, 14), date(2026, 9, 25), "Dossier audit peak; annual leave needs manager approval", ("annual",), 4),
)
# fmt: on


def blackout_period_rows(
    organization_id: UUID,
    *,
    unit_ids: dict[str, UUID],
    user_ids: dict[int, UUID],
) -> list[dict[str, Any]]:
    return [
        {
            "id": blackout_period_id(index),
            "organization_id": organization_id,
            "org_unit_id": unit_ids[unit_code] if unit_code is not None else None,
            "code": code,
            "name": name,
            "starts_on": starts_on,
            "ends_on": ends_on,
            "reason": reason,
            "affects_absence_types": list(affects),
            "blocks_auto_approval": True,
            "allows_exceptions": True,
            "created_by_user_id": user_ids[creator_index],
            "created_at": CREATED_AT,
            "updated_at": CREATED_AT,
            "version": 0,
        }
        for (
            index,
            unit_code,
            code,
            name,
            starts_on,
            ends_on,
            reason,
            affects,
            creator_index,
        ) in _BLACKOUT_ROWS
    ]
