"""Seed rows for absence types, accrual rules and the HR delegation anchor.

No employees, balances or absences are seeded here yet; those belong to the next T02 slice.
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from typing import Any
from uuid import UUID

from staffloop.domain.absences.absence_type import ABSENCE_TYPES, AbsenceCode

CREATED_AT = datetime(2025, 12, 1, tzinfo=UTC)
DELEGATION_ID = UUID("11000000-0000-4000-8000-000000000001")

ABSENCE_TYPE_IDS: dict[AbsenceCode, UUID] = {
    AbsenceCode.ANNUAL: UUID("0a000000-0000-4000-8000-000000000001"),
    AbsenceCode.SICK: UUID("0a000000-0000-4000-8000-000000000002"),
    AbsenceCode.UNPAID: UUID("0a000000-0000-4000-8000-000000000003"),
    AbsenceCode.MATERNITY: UUID("0a000000-0000-4000-8000-000000000004"),
    AbsenceCode.PARENTAL_PAID: UUID("0a000000-0000-4000-8000-000000000005"),
    AbsenceCode.PARENTAL_UNPAID: UUID("0a000000-0000-4000-8000-000000000006"),
    AbsenceCode.TIME_OFF: UUID("0a000000-0000-4000-8000-000000000007"),
}

ACCRUAL_RULE_TYPES: dict[str, AbsenceCode] = {
    "AR-ANNUAL-2026": AbsenceCode.ANNUAL,
    "AR-ANNUAL-2028": AbsenceCode.ANNUAL,
    "AR-UNPAID-CAP": AbsenceCode.UNPAID,
}

ACCRUAL_RULE_IDS: dict[str, UUID] = {
    "AR-ANNUAL-2026": UUID("0b000000-0000-4000-8000-000000000001"),
    "AR-ANNUAL-2028": UUID("0b000000-0000-4000-8000-000000000002"),
    "AR-UNPAID-CAP": UUID("0b000000-0000-4000-8000-000000000003"),
}


def absence_type_rows(organization_id: UUID) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for code, absence_type in ABSENCE_TYPES.items():
        rows.append(
            {
                "id": ABSENCE_TYPE_IDS[code],
                "organization_id": organization_id,
                "code": code.value,
                "unit": absence_type.unit.value,
                "requires_approval": absence_type.requires_approval,
                "requires_documents": absence_type.requires_documents,
                "document_kind": absence_type.document_kind,
                "document_gate": absence_type.document_gate,
                "coverage_alert": absence_type.coverage_alert,
                "paid": absence_type.paid,
                "statutory": absence_type.statutory,
                "policy_only": absence_type.policy_only,
                "max_days_per_year": absence_type.max_days_per_year,
                "max_days_per_request": absence_type.max_days_per_request,
                "min_split_part_days": absence_type.min_split_part_days,
                "payment_config": dict(absence_type.payment_config) or None,
                "variants": dict(absence_type.variants) or None,
                "legal_basis": absence_type.legal_basis,
                "source_ref": absence_type.source_ref,
                "verify": absence_type.verify,
                "pending_reform": absence_type.pending_reform,
                "is_active": absence_type.is_active,
                "created_at": CREATED_AT,
                "updated_at": CREATED_AT,
                "version": 0,
            }
        )
    return rows


def accrual_rule_rows(organization_id: UUID) -> list[dict[str, Any]]:
    return [
        {
            "id": ACCRUAL_RULE_IDS["AR-ANNUAL-2026"],
            "organization_id": organization_id,
            "absence_type_id": ABSENCE_TYPE_IDS[AbsenceCode.ANNUAL],
            "code": "AR-ANNUAL-2026",
            "method": "annual_grant",
            "days_per_year": 28,
            "waiting_period_months": 6,
            "prorate_by_fte": False,
            "effective_from": date(2026, 1, 1),
            "effective_to": None,
            "legal_basis": "Codul muncii art. 113(1), 115(1)",
            "source_ref": "SPEC/03_POLICIES.yaml#legal_defaults.annual_leave",
            "verify": False,
            "pending_reform": True,
            "is_active": True,
            "created_at": CREATED_AT,
            "updated_at": CREATED_AT,
            "version": 0,
        },
        {
            "id": ACCRUAL_RULE_IDS["AR-ANNUAL-2028"],
            "organization_id": organization_id,
            "absence_type_id": ABSENCE_TYPE_IDS[AbsenceCode.ANNUAL],
            "code": "AR-ANNUAL-2028",
            "method": "annual_grant",
            "days_per_year": 22,
            "waiting_period_months": 6,
            "prorate_by_fte": False,
            "effective_from": date(2028, 1, 1),
            "effective_to": None,
            "legal_basis": "Government-approved draft reform, not in force in 2026",
            "source_ref": "SPEC/03_POLICIES.yaml#approval_policy_v1.policy_versions",
            "verify": True,
            "pending_reform": True,
            "is_active": False,
            "created_at": CREATED_AT,
            "updated_at": CREATED_AT,
            "version": 0,
        },
        {
            "id": ACCRUAL_RULE_IDS["AR-UNPAID-CAP"],
            "organization_id": organization_id,
            "absence_type_id": ABSENCE_TYPE_IDS[AbsenceCode.UNPAID],
            "code": "AR-UNPAID-CAP",
            "method": "entitlement_cap",
            "days_per_year": 120,
            "waiting_period_months": 0,
            "prorate_by_fte": False,
            "effective_from": date(2026, 1, 1),
            "effective_to": None,
            "legal_basis": "Codul muncii art. 120",
            "source_ref": "SPEC/03_POLICIES.yaml#absence_types.unpaid",
            "verify": False,
            "pending_reform": False,
            "is_active": True,
            "created_at": CREATED_AT,
            "updated_at": CREATED_AT,
            "version": 0,
        },
    ]


def delegation_rule_rows(organization_id: UUID, user_ids: dict[int, UUID]) -> list[dict[str, Any]]:
    return [
        {
            "id": DELEGATION_ID,
            "organization_id": organization_id,
            "delegator_user_id": user_ids[2],
            "delegate_user_id": user_ids[1],
            "scope": "all",
            "reason_code": "maternity_leave",
            "reason": (
                "HR account disabled during maternity leave (126 calendar days); "
                "rights delegated to the director for the AC-06 anchor."
            ),
            "starts_at": datetime(2026, 4, 1, 21, 0, tzinfo=UTC),
            "ends_at": datetime(2026, 8, 5, 21, 0, tzinfo=UTC),
            "is_active": True,
            "revoked_at": None,
            "created_by_user_id": user_ids[14],
            "created_at": datetime(2026, 4, 1, 15, 0, tzinfo=UTC),
            "updated_at": datetime(2026, 4, 1, 15, 0, tzinfo=UTC),
            "version": 0,
        }
    ]
