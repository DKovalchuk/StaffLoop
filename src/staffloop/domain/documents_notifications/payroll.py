"""Payroll export rows and the stable pay-code mapping (SPEC/16_DOCUMENTS.md §10.4).

One row is per employee × absence × pay code × period. The sick split produces ``SICK_ER`` and
``SICK_CNAS``; every other absence type maps to one code. Monetary calculation is out of scope:
``amount`` and ``currency`` stay null. The CSV/export layer (T10) reads these rows and never
recomputes the split.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from enum import StrEnum
from uuid import UUID

from staffloop.domain.absences.absence_type import AbsenceCode
from staffloop.domain.shared.entity import Entity
from staffloop.domain.shared.errors import InvariantViolation


class ExportKind(StrEnum):
    PONTAJ = "pontaj"
    BORDEROU = "borderou"


PAY_CODE_BY_ABSENCE: dict[AbsenceCode, str] = {
    AbsenceCode.ANNUAL: "ANN",
    AbsenceCode.UNPAID: "UNPAID",
    AbsenceCode.MATERNITY: "MAT",
    AbsenceCode.PARENTAL_PAID: "PAR_PAID",
    AbsenceCode.PARENTAL_UNPAID: "PAR_UNPAID",
    AbsenceCode.TIME_OFF: "TIMEOFF",
}
SICK_EMPLOYER_CODE = "SICK_ER"
SICK_CNAS_CODE = "SICK_CNAS"


def pay_code_for_absence(code: AbsenceCode | str) -> str:
    """Map a non-sick absence type to its borderou pay code."""
    absence_code = code if isinstance(code, AbsenceCode) else AbsenceCode(code)
    try:
        return PAY_CODE_BY_ABSENCE[absence_code]
    except KeyError as exc:
        raise InvariantViolation(
            "payroll.pay_code.unmapped", details={"absence_type": absence_code.value}
        ) from exc


def borderou_period(starts_on: date) -> date:
    """The first day of the month that contains ``starts_on``."""
    if isinstance(starts_on, datetime) or not isinstance(starts_on, date):
        raise InvariantViolation("payroll.period.invalid")
    return date(starts_on.year, starts_on.month, 1)


def _decimal(value: object, code: str) -> Decimal:
    try:
        parsed = value if isinstance(value, Decimal) else Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise InvariantViolation(code) from exc
    if not parsed.is_finite() or parsed < 0:
        raise InvariantViolation(code)
    return parsed


@dataclass(eq=False, kw_only=True)
class PayrollExportRow(Entity[UUID]):
    """One ``payroll_export_rows`` record."""

    organization_id: UUID
    employee_id: UUID
    export_kind: ExportKind
    period_month: date
    pay_code: str
    days: Decimal = Decimal("0")
    hours: Decimal = Decimal("0")
    generated_at: datetime
    created_at: datetime
    updated_at: datetime
    absence_id: UUID | None = None
    absence_type_code: str | None = None
    amount: Decimal | None = None
    currency: str | None = None
    description: str | None = None
    export_batch_id: UUID | None = None

    def __post_init__(self) -> None:
        if self.period_month != borderou_period(self.period_month):
            raise InvariantViolation("payroll.period.not_month_start")
        if not self.pay_code.strip():
            raise InvariantViolation("payroll.pay_code.required")
        object.__setattr__(self, "days", _decimal(self.days, "payroll.days.invalid"))
        object.__setattr__(self, "hours", _decimal(self.hours, "payroll.hours.invalid"))
        if self.amount is not None:
            object.__setattr__(self, "amount", _decimal(self.amount, "payroll.amount.invalid"))
        if self.currency is not None and not (len(self.currency) == 3 and self.currency.isupper()):
            raise InvariantViolation("payroll.currency.invalid")
        for instant in (self.generated_at, self.created_at, self.updated_at):
            if instant.tzinfo is None:
                raise InvariantViolation("payroll.instant.naive")

    @classmethod
    def for_absence(
        cls,
        *,
        row_id: UUID,
        organization_id: UUID,
        employee_id: UUID,
        absence_id: UUID,
        absence_type_code: AbsenceCode,
        starts_on: date,
        days: object,
        now: datetime,
        hours: object = Decimal("0"),
        description: str | None = None,
        export_kind: ExportKind = ExportKind.BORDEROU,
        pay_code: str | None = None,
    ) -> PayrollExportRow:
        return cls(
            id=row_id,
            organization_id=organization_id,
            employee_id=employee_id,
            absence_id=absence_id,
            absence_type_code=absence_type_code.value,
            export_kind=export_kind,
            period_month=borderou_period(starts_on),
            pay_code=pay_code or pay_code_for_absence(absence_type_code),
            days=_decimal(days, "payroll.days.invalid"),
            hours=_decimal(hours, "payroll.hours.invalid"),
            description=description,
            generated_at=now,
            created_at=now,
            updated_at=now,
        )

    @classmethod
    def sick_rows(
        cls,
        *,
        row_id_employer: UUID,
        row_id_cnas: UUID,
        organization_id: UUID,
        employee_id: UUID,
        absence_id: UUID,
        starts_on: date,
        employer_days: object,
        cnas_days: object,
        now: datetime,
        description: str | None = None,
    ) -> tuple[PayrollExportRow, ...]:
        rows: list[PayrollExportRow] = []
        for row_id, pay_code, days in (
            (row_id_employer, SICK_EMPLOYER_CODE, employer_days),
            (row_id_cnas, SICK_CNAS_CODE, cnas_days),
        ):
            if _decimal(days, "payroll.days.invalid") == 0:
                continue
            rows.append(
                cls.for_absence(
                    row_id=row_id,
                    organization_id=organization_id,
                    employee_id=employee_id,
                    absence_id=absence_id,
                    absence_type_code=AbsenceCode.SICK,
                    starts_on=starts_on,
                    days=days,
                    now=now,
                    description=description,
                    pay_code=pay_code,
                )
            )
        return tuple(rows)

    @classmethod
    def reconstitute(cls, **values: object) -> PayrollExportRow:
        return cls(**values)  # type: ignore[arg-type]
