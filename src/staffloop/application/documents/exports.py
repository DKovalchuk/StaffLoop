"""Build pontaj and borderou CSV exports (SPEC/16 §10, AC-11).

The exports are read-only and deterministic: stable column order, UTF-8 BOM, `;` separator,
CRLF and localized dates/decimals. Monetary calculation is out of scope; the pay code is the
integration point. The sick split comes from `payroll_export_rows` and is never recomputed.
"""

from __future__ import annotations

import csv
import io
from collections import defaultdict
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from hashlib import sha256
from typing import Any
from uuid import UUID

from staffloop.core.clock import Clock
from staffloop.domain.availability.calendar import HolidayCalendar
from staffloop.domain.documents_notifications.payroll import ExportKind, borderou_period

PAYER = {
    "BASE": "employer",
    "HOL": "employer",
    "ANN": "employer",
    "SICK_ER": "employer",
    "SICK_CNAS": "cnas",
    "UNPAID": "none",
    "MAT": "cnas",
    "PAR_PAID": "cnas",
    "PAR_UNPAID": "none",
    "TIMEOFF": "employer",
    "ABS": "none",
}
BORDEROU_HEADER = (
    "employee_no",
    "employee_name",
    "org_unit",
    "period",
    "absence_type",
    "pay_code",
    "days",
    "unit",
    "start_date",
    "end_date",
    "payer",
    "request_no",
    "order_doc_number",
    "source_absence_id",
    "description",
)
PONTAJ_HEADER = (
    "employee_no",
    "employee_name",
    "org_unit",
    "position",
    "period",
    "term_type",
    "fte",
    "work_schedule",
    *[f"day_{day:02d}" for day in range(1, 32)],
    "days_worked",
    "days_annual_leave",
    "days_sick_employer",
    "days_sick_cnas",
    "days_unpaid",
    "days_maternity",
    "days_parental",
    "days_time_off",
    "days_absent",
    "total_paid_days",
    "total_unpaid_days",
)
_COUNT_COLUMNS = {
    "days_worked": "BASE",
    "days_annual_leave": "ANN",
    "days_sick_employer": "SICK_ER",
    "days_sick_cnas": "SICK_CNAS",
    "days_unpaid": "UNPAID",
    "days_maternity": "MAT",
    "days_parental": "PAR_PAID",
    "days_time_off": "TIMEOFF",
}


@dataclass(frozen=True, slots=True)
class PayrollExport:
    file_name: str
    content: bytes
    sha256: str
    row_count: int


class BuildPayrollExport:
    def __init__(
        self,
        uow_factory: Callable[[], Any],
        *,
        clock: Clock,
    ) -> None:
        self._uow_factory = uow_factory
        self._clock = clock

    def execute(
        self,
        *,
        organization_id: UUID,
        period_month: date,
        kind: ExportKind,
        calendar: HolidayCalendar,
        org_unit_id: UUID | None = None,
    ) -> PayrollExport:
        period = borderou_period(period_month)
        with self._uow_factory() as uow:
            rows = uow.payroll_read.rows(
                organization_id=organization_id,
                period_month=period,
                org_unit_id=org_unit_id,
            )
        if kind is ExportKind.BORDEROU:
            lines = [_borderou_line(row) for row in rows]
            header: Sequence[str] = BORDEROU_HEADER
        else:
            header = PONTAJ_HEADER
            lines = _pontaj_lines(rows, calendar)
        content = _csv_bytes(header, lines)
        return PayrollExport(
            file_name=f"{kind.value}_{period:%Y-%m}.csv",
            content=content,
            sha256=sha256(content).hexdigest(),
            row_count=len(lines),
        )


def _csv_bytes(header: Sequence[str], lines: Sequence[Sequence[object]]) -> bytes:
    output = io.StringIO(newline="")
    writer = csv.writer(output, delimiter=";", lineterminator="\r\n")
    writer.writerow(header)
    writer.writerows(lines)
    return ("\ufeff" + output.getvalue()).encode("utf-8")


def _borderou_line(row: Mapping[str, Any]) -> list[object]:
    return [
        row["employee_no"],
        f"{row['last_name']} {row['first_name']}".strip(),
        row["org_unit"],
        row["period_month"].strftime("%Y-%m"),
        row["absence_type_code"] or "",
        row["pay_code"],
        _number(row["days"]),
        row["unit"] or "",
        _date(row["starts_on"]),
        _date(row["ends_on"]),
        PAYER.get(row["pay_code"], "none"),
        row["request_no"] or "",
        row["order_doc_number"] or "",
        str(row["absence_id"]) if row["absence_id"] else "",
        row["description"] or "",
    ]


def _pontaj_lines(
    rows: Sequence[Mapping[str, Any]], calendar: HolidayCalendar
) -> list[list[object]]:
    grouped: dict[UUID, list[Mapping[str, Any]]] = defaultdict(list)
    for row in rows:
        grouped[row["employee_id"]].append(row)
    lines: list[list[object]] = []
    for employee_rows in grouped.values():
        first = employee_rows[0]
        cells = _day_cells(employee_rows, calendar)
        counts = {column: cells.count(code) for column, code in _COUNT_COLUMNS.items()}
        counts["days_absent"] = cells.count("ABS")
        paid = sum(
            counts[column] for column in ("days_worked", "days_annual_leave", "days_sick_employer")
        ) + cells.count("HOL")
        unpaid = counts["days_unpaid"] + counts["days_absent"]
        lines.append(
            [
                first["employee_no"],
                f"{first['last_name']} {first['first_name']}".strip(),
                first["org_unit"],
                first["position"] or "",
                first["period_month"].strftime("%Y-%m"),
                first["term_type"] or "",
                _fte(first["fte"]),
                first["schedule_kind"] or "",
                *cells,
                *(counts[column] for column in _COUNT_COLUMNS),
                counts["days_absent"],
                paid,
                unpaid,
            ]
        )
    return lines


def _day_cells(rows: Sequence[Mapping[str, Any]], calendar: HolidayCalendar) -> list[str]:
    period = rows[0]["period_month"]
    days_in_month = (
        date(period.year + (period.month == 12), (period.month % 12) + 1, 1)
        - date(period.year, period.month, 1)
    ).days
    cells: list[str] = []
    for day in range(1, 32):
        if day > days_in_month:
            cells.append("")
            continue
        current = date(period.year, period.month, day)
        covering = [
            row
            for row in rows
            if row["starts_on"] and row["starts_on"] <= current <= row["ends_on"]
        ]
        if covering:
            cells.append(_absence_code(covering, current))
        elif calendar.is_non_working(current):
            cells.append("HOL")
        elif current.weekday() < 5:
            cells.append("BASE")
        else:
            cells.append("")
    return cells


def _absence_code(rows: Sequence[Mapping[str, Any]], current: date) -> str:
    sick = [row for row in rows if row["pay_code"] in {"SICK_ER", "SICK_CNAS"}]
    if len({row["pay_code"] for row in sick}) > 1:
        employer_days = sum(int(row["days"]) for row in sick if row["pay_code"] == "SICK_ER")
        start = min(row["starts_on"] for row in sick)
        return "SICK_ER" if (current - start).days < employer_days else "SICK_CNAS"
    return str(rows[0]["pay_code"])


def _fte(value: object) -> str:
    return f"{Decimal(str(value)):.1f}".replace(".", ",")


def _number(value: object) -> str:
    decimal = Decimal(str(value))
    if decimal == decimal.to_integral_value():
        return str(int(decimal))
    return format(decimal.normalize(), "f").replace(".", ",")


def _date(value: date | None) -> str:
    return value.strftime("%d.%m.%Y") if value else ""
