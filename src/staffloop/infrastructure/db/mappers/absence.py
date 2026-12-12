"""Explicit mappers for absence types, balances and absences."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from staffloop.domain.absences.absence import Absence, AbsenceStatus
from staffloop.domain.absences.absence_type import AbsenceCode, AbsenceType, AbsenceUnit
from staffloop.domain.absences.balance import LeaveBalance


def absence_type_to_domain(row: Any) -> AbsenceType:
    return AbsenceType(
        code=AbsenceCode(row.code),
        unit=AbsenceUnit(row.unit),
        requires_approval=row.requires_approval,
        requires_documents=row.requires_documents,
        document_gate=row.document_gate,
        coverage_alert=row.coverage_alert,
        paid=row.paid,
        statutory=row.statutory,
        policy_only=row.policy_only,
        max_days_per_year=row.max_days_per_year,
        max_days_per_request=row.max_days_per_request,
        min_split_part_days=row.min_split_part_days,
        legal_basis=row.legal_basis,
        source_ref=row.source_ref,
        document_kind=row.document_kind,
        payment_config=dict(row.payment_config or {}),
        variants=dict(row.variants or {}),
        verify=row.verify,
        pending_reform=row.pending_reform,
        is_active=row.is_active,
    )


def balance_to_domain(row: Any) -> LeaveBalance:
    return LeaveBalance.reconstitute(
        id=row.id,
        version=row.version,
        organization_id=row.organization_id,
        employee_id=row.employee_id,
        absence_type_id=row.absence_type_id,
        period_year=row.period_year,
        unit=AbsenceUnit(row.unit),
        entitlement_days=Decimal(row.entitlement_days),
        carried_over_days=Decimal(row.carried_over_days),
        used_days=Decimal(row.used_days),
        pending_days=Decimal(row.pending_days),
        adjustment_days=Decimal(row.adjustment_days),
        expires_at=row.expires_at,
    )


def balance_to_row(balance: LeaveBalance) -> dict[str, Any]:
    return {
        "id": balance.id,
        "organization_id": balance.organization_id,
        "employee_id": balance.employee_id,
        "absence_type_id": balance.absence_type_id,
        "period_year": balance.period_year,
        "unit": balance.unit.value,
        "entitlement_days": balance.entitlement_days,
        "carried_over_days": balance.carried_over_days,
        "used_days": balance.used_days,
        "pending_days": balance.pending_days,
        "adjustment_days": balance.adjustment_days,
        "expires_at": balance.expires_at,
        "version": balance.version,
    }


def absence_to_domain(row: Any) -> Absence:
    return Absence.reconstitute(
        id=row.id,
        version=row.version,
        organization_id=row.organization_id,
        employee_id=row.employee_id,
        absence_type_id=row.absence_type_id,
        status=AbsenceStatus(row.status),
        starts_on=row.starts_on,
        ends_on=row.ends_on,
        unit=AbsenceUnit(row.unit),
        days_count=Decimal(row.days_count),
        working_days_count=Decimal(row.working_days_count),
        hours_count=Decimal(row.hours_count),
        request_id=row.request_id,
        document_id=row.document_id,
        coverage_alert=row.coverage_alert,
        pay_split=row.pay_split,
        coverage_snapshot=row.coverage_snapshot,
        recorded_by_user_id=row.recorded_by_user_id,
        recorded_at=row.recorded_at,
    )


def absence_to_row(absence: Absence) -> dict[str, Any]:
    return {
        "id": absence.id,
        "organization_id": absence.organization_id,
        "employee_id": absence.employee_id,
        "absence_type_id": absence.absence_type_id,
        "request_id": absence.request_id,
        "status": absence.status.value,
        "starts_on": absence.starts_on,
        "ends_on": absence.ends_on,
        "unit": absence.unit.value,
        "days_count": absence.days_count,
        "working_days_count": absence.working_days_count,
        "hours_count": absence.hours_count,
        "document_id": absence.document_id,
        "coverage_alert": absence.coverage_alert,
        "pay_split": absence.pay_split,
        "coverage_snapshot": absence.coverage_snapshot,
        "recorded_by_user_id": absence.recorded_by_user_id,
        "recorded_at": absence.recorded_at,
        "version": absence.version,
    }
