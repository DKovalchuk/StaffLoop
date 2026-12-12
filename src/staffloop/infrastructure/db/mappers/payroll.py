"""Mapper for payroll export rows."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from staffloop.domain.documents_notifications.payroll import ExportKind, PayrollExportRow


def payroll_to_row(row: PayrollExportRow) -> dict[str, Any]:
    return {
        "id": row.id,
        "organization_id": row.organization_id,
        "employee_id": row.employee_id,
        "absence_id": row.absence_id,
        "export_kind": row.export_kind.value,
        "period_month": row.period_month,
        "pay_code": row.pay_code,
        "absence_type_code": row.absence_type_code,
        "days": row.days,
        "hours": row.hours,
        "amount": row.amount,
        "currency": row.currency,
        "description": row.description,
        "export_batch_id": row.export_batch_id,
        "generated_at": row.generated_at,
        "updated_at": row.updated_at,
        "version": row.version,
    }


def payroll_to_domain(row: Any) -> PayrollExportRow:
    return PayrollExportRow.reconstitute(
        id=row.id,
        version=row.version,
        organization_id=row.organization_id,
        employee_id=row.employee_id,
        absence_id=row.absence_id,
        export_kind=ExportKind(row.export_kind),
        period_month=row.period_month,
        pay_code=row.pay_code,
        absence_type_code=row.absence_type_code,
        days=Decimal(row.days),
        hours=Decimal(row.hours),
        amount=Decimal(row.amount) if row.amount is not None else None,
        currency=row.currency,
        description=row.description,
        export_batch_id=row.export_batch_id,
        generated_at=row.generated_at,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )
