"""Synthetic work schedules and positions from SPEC/06_SEED.yaml.

Rows are explicit constants: the seed is a deterministic demo fixture, not a business use
case. Ids are resolved by the runner from natural keys, so a database that already contains
these codes keeps its rows.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

CREATED_AT = datetime(2025, 12, 1, tzinfo=UTC)


def work_schedule_id(index: int) -> UUID:
    return UUID(f"08000000-0000-4000-8000-{index:012d}")


def position_id(index: int) -> UUID:
    return UUID(f"03000000-0000-4000-8000-{index:012d}")


def employee_id(index: int) -> UUID:
    return UUID(f"06000000-0000-4000-8000-{index:012d}")


def contract_id(index: int) -> UUID:
    return UUID(f"07000000-0000-4000-8000-{index:012d}")


@dataclass(frozen=True, slots=True)
class WorkScheduleSeed:
    index: int
    code: str
    name: str
    kind: str
    weekly_hours: Decimal
    workdays: tuple[int, ...] | None
    daily_hours: Decimal
    break_minutes: int
    fte: Decimal
    rotation_cycle_days: int | None = None
    rotation_on_days: int | None = None
    rotation_anchor_date: date | None = None


WORK_SCHEDULES: tuple[WorkScheduleSeed, ...] = (
    WorkScheduleSeed(
        1,
        "SCH-STD-5-2",
        "Standard 5/2 (40h)",
        "weekly",
        Decimal("40.00"),
        (1, 2, 3, 4, 5),
        Decimal("8.00"),
        60,
        Decimal("1.00"),
    ),
    WorkScheduleSeed(
        2,
        "SCH-ROT-2-2",
        "Rotation 2/2 (12h shifts)",
        "rotation_2_2",
        Decimal("42.00"),
        None,
        Decimal("12.00"),
        60,
        Decimal("1.00"),
        rotation_cycle_days=4,
        rotation_on_days=2,
        rotation_anchor_date=date(2026, 1, 5),
    ),
    WorkScheduleSeed(
        3,
        "SCH-PT-0-5",
        "Part time 0.5 FTE (20h)",
        "hourly",
        Decimal("20.00"),
        (1, 2, 3, 4, 5),
        Decimal("4.00"),
        30,
        Decimal("0.50"),
    ),
)


@dataclass(frozen=True, slots=True)
class PositionSeed:
    index: int
    unit_code: str
    code: str
    title: str
    role_family: str
    fte: Decimal
    is_manager: bool
    schedule_index: int


POSITIONS: tuple[PositionSeed, ...] = (
    PositionSeed(1, "MGMT", "POS-001", "Director", "leadership", Decimal("1.00"), True, 1),
    PositionSeed(2, "HRADM", "POS-002", "HR Manager", "hr", Decimal("1.00"), True, 1),
    PositionSeed(
        3, "HRADM", "POS-003", "Office Administrator", "support", Decimal("0.50"), False, 3
    ),
    PositionSeed(
        4, "DOCS", "POS-004", "Head of Document Services", "leadership", Decimal("1.00"), True, 1
    ),
    PositionSeed(
        5,
        "DOCS",
        "POS-005",
        "Senior Document Specialist",
        "document_specialist",
        Decimal("1.00"),
        False,
        1,
    ),
    PositionSeed(
        6,
        "DOCS",
        "POS-006",
        "Document Specialist A",
        "document_specialist",
        Decimal("1.00"),
        False,
        1,
    ),
    PositionSeed(
        7,
        "DOCS",
        "POS-007",
        "Document Specialist B",
        "document_specialist",
        Decimal("1.00"),
        False,
        2,
    ),
    PositionSeed(
        8,
        "DOCS",
        "POS-008",
        "Document Specialist C",
        "document_specialist",
        Decimal("1.00"),
        False,
        1,
    ),
    PositionSeed(
        9,
        "DOCS",
        "POS-009",
        "Client Coordinator A",
        "client_coordinator",
        Decimal("1.00"),
        False,
        1,
    ),
    PositionSeed(
        10,
        "DOCS",
        "POS-010",
        "Client Coordinator B",
        "client_coordinator",
        Decimal("1.00"),
        False,
        1,
    ),
    PositionSeed(11, "FIN", "POS-011", "Head of Finance", "leadership", Decimal("1.00"), True, 1),
    PositionSeed(12, "FIN", "POS-012", "Accountant", "finance", Decimal("1.00"), False, 1),
    PositionSeed(13, "FIN", "POS-013", "Payroll Assistant", "finance", Decimal("1.00"), False, 1),
)


def work_schedule_rows(organization_id: UUID) -> list[dict[str, Any]]:
    return [
        {
            "id": work_schedule_id(schedule.index),
            "organization_id": organization_id,
            "code": schedule.code,
            "name": schedule.name,
            "kind": schedule.kind,
            "timezone": "Europe/Chisinau",
            "weekly_hours": schedule.weekly_hours,
            "workdays": list(schedule.workdays) if schedule.workdays is not None else None,
            "daily_hours": schedule.daily_hours,
            "break_minutes": schedule.break_minutes,
            "fte": schedule.fte,
            "rotation_cycle_days": schedule.rotation_cycle_days,
            "rotation_on_days": schedule.rotation_on_days,
            "rotation_anchor_date": schedule.rotation_anchor_date,
            "is_active": True,
            "effective_from": date(2026, 1, 1),
            "effective_to": None,
            "created_at": CREATED_AT,
            "updated_at": CREATED_AT,
            "version": 0,
        }
        for schedule in WORK_SCHEDULES
    ]


def position_rows(
    organization_id: UUID,
    *,
    unit_ids: dict[str, UUID],
    schedule_ids: dict[int, UUID],
) -> list[dict[str, Any]]:
    return [
        {
            "id": position_id(position.index),
            "organization_id": organization_id,
            "org_unit_id": unit_ids[position.unit_code],
            "code": position.code,
            "title": position.title,
            "role_family": position.role_family,
            "fte": position.fte,
            "is_manager": position.is_manager,
            "default_schedule_id": schedule_ids[position.schedule_index],
            "is_active": True,
            "created_at": CREATED_AT,
            "updated_at": CREATED_AT,
            "version": 0,
        }
        for position in POSITIONS
    ]


@dataclass(frozen=True, slots=True)
class EmployeeSeed:
    index: int
    employee_no: str
    unit_code: str
    position_index: int
    manager_index: int | None
    status: str
    hire_date: date
    probation_start_date: date
    probation_end_date: date
    fte: Decimal
    schedule_index: int
    termination_date: date | None = None
    termination_reason: str | None = None


# fmt: off
_EMPLOYEE_ROWS: tuple[tuple[object, ...], ...] = (
    (1, "EMP-0001", "MGMT", 1, None, "active", date(2019, 2, 1), date(2019, 2, 1), date(2019, 5, 1), Decimal("1.00"), 1),
    (2, "EMP-0002", "HRADM", 2, 1, "on_leave", date(2020, 9, 1), date(2020, 9, 1), date(2020, 12, 1), Decimal("1.00"), 1),
    (3, "EMP-0003", "HRADM", 3, 2, "active", date(2024, 3, 11), date(2024, 3, 11), date(2024, 6, 11), Decimal("0.50"), 3),
    (4, "EMP-0004", "DOCS", 4, 1, "active", date(2018, 6, 15), date(2018, 6, 15), date(2018, 9, 15), Decimal("1.00"), 1),
    (5, "EMP-0005", "DOCS", 5, 4, "active", date(2020, 1, 20), date(2020, 1, 20), date(2020, 4, 20), Decimal("1.00"), 1),
    (6, "EMP-0006", "DOCS", 6, 4, "active", date(2022, 5, 3), date(2022, 5, 3), date(2022, 8, 3), Decimal("1.00"), 1),
    (7, "EMP-0007", "DOCS", 7, 4, "active", date(2023, 2, 13), date(2023, 2, 13), date(2023, 5, 13), Decimal("1.00"), 2),
    (8, "EMP-0008", "DOCS", 8, 4, "active", date(2024, 9, 2), date(2024, 9, 2), date(2024, 12, 2), Decimal("1.00"), 1),
    (9, "EMP-0009", "DOCS", 9, 4, "leaving", date(2021, 11, 8), date(2021, 11, 8), date(2022, 2, 8), Decimal("1.00"), 1, date(2026, 6, 22), "resignation"),
    (10, "EMP-0010", "DOCS", 10, 4, "active", date(2023, 8, 21), date(2023, 8, 21), date(2023, 11, 21), Decimal("1.00"), 1),
    (11, "EMP-0011", "FIN", 11, 1, "active", date(2019, 10, 7), date(2019, 10, 7), date(2020, 1, 7), Decimal("1.00"), 1),
    (12, "EMP-0012", "FIN", 12, 11, "active", date(2021, 4, 12), date(2021, 4, 12), date(2021, 7, 12), Decimal("1.00"), 1),
    (13, "EMP-0013", "FIN", 13, 11, "active", date(2025, 1, 13), date(2025, 1, 13), date(2025, 4, 13), Decimal("1.00"), 1),
)
# fmt: on


def _employee(row: tuple[object, ...]) -> EmployeeSeed:
    return EmployeeSeed(*row)  # type: ignore[arg-type]


EMPLOYEES: tuple[EmployeeSeed, ...] = tuple(_employee(row) for row in _EMPLOYEE_ROWS)


@dataclass(frozen=True, slots=True)
class ContractSeed:
    index: int
    employee_index: int
    contract_no: str
    term_type: str
    start_date: date
    end_date: date | None
    probation_end_date: date
    weekly_hours: Decimal
    fte: Decimal
    gross_salary: Decimal
    signed_at: datetime


# fmt: off
_CONTRACT_ROWS: tuple[tuple[object, ...], ...] = (
    (1, 1, "CIM-2019-001", "indefinite", date(2019, 2, 1), None, date(2019, 5, 3), Decimal("40.00"), Decimal("1.00"), Decimal("45000.00"), datetime.fromisoformat("2019-01-28T10:00:00+02:00")),
    (2, 2, "CIM-2020-004", "indefinite", date(2020, 9, 1), None, date(2020, 12, 1), Decimal("40.00"), Decimal("1.00"), Decimal("28000.00"), datetime.fromisoformat("2020-08-28T10:00:00+03:00")),
    (3, 3, "CIM-2024-002", "indefinite", date(2024, 3, 11), None, date(2024, 6, 10), Decimal("20.00"), Decimal("0.50"), Decimal("9000.00"), datetime.fromisoformat("2024-03-06T10:00:00+02:00")),
    (4, 4, "CIM-2018-003", "indefinite", date(2018, 6, 15), None, date(2018, 9, 14), Decimal("40.00"), Decimal("1.00"), Decimal("32000.00"), datetime.fromisoformat("2018-06-12T10:00:00+03:00")),
    (5, 5, "CIM-2020-001", "indefinite", date(2020, 1, 20), None, date(2020, 4, 20), Decimal("40.00"), Decimal("1.00"), Decimal("18000.00"), datetime.fromisoformat("2020-01-16T10:00:00+02:00")),
    (6, 6, "CIM-2022-005", "indefinite", date(2022, 5, 3), None, date(2022, 8, 2), Decimal("40.00"), Decimal("1.00"), Decimal("14000.00"), datetime.fromisoformat("2022-04-29T10:00:00+03:00")),
    (7, 7, "CIM-2023-001", "fixed_term", date(2023, 2, 13), date(2026, 12, 31), date(2023, 5, 15), Decimal("42.00"), Decimal("1.00"), Decimal("13500.00"), datetime.fromisoformat("2023-02-10T10:00:00+02:00")),
    (8, 8, "CIM-2024-006", "indefinite", date(2024, 9, 2), None, date(2024, 12, 2), Decimal("40.00"), Decimal("1.00"), Decimal("13000.00"), datetime.fromisoformat("2024-08-29T10:00:00+03:00")),
    (9, 9, "CIM-2021-009", "indefinite", date(2021, 11, 8), None, date(2022, 2, 7), Decimal("40.00"), Decimal("1.00"), Decimal("12000.00"), datetime.fromisoformat("2021-11-04T10:00:00+02:00")),
    (10, 10, "CIM-2023-010", "indefinite", date(2023, 8, 21), None, date(2023, 11, 20), Decimal("40.00"), Decimal("1.00"), Decimal("11500.00"), datetime.fromisoformat("2023-08-17T10:00:00+03:00")),
    (11, 11, "CIM-2019-007", "indefinite", date(2019, 10, 7), None, date(2020, 1, 6), Decimal("40.00"), Decimal("1.00"), Decimal("30000.00"), datetime.fromisoformat("2019-10-03T10:00:00+03:00")),
    (12, 12, "CIM-2021-004", "indefinite", date(2021, 4, 12), None, date(2021, 7, 12), Decimal("40.00"), Decimal("1.00"), Decimal("17000.00"), datetime.fromisoformat("2021-04-08T10:00:00+03:00")),
    (13, 13, "CIM-2025-001", "indefinite", date(2025, 1, 13), None, date(2025, 4, 14), Decimal("40.00"), Decimal("1.00"), Decimal("11000.00"), datetime.fromisoformat("2025-01-10T10:00:00+02:00")),
)
# fmt: on


def _contract(row: tuple[object, ...]) -> ContractSeed:
    return ContractSeed(*row)  # type: ignore[arg-type]


CONTRACTS: tuple[ContractSeed, ...] = tuple(_contract(row) for row in _CONTRACT_ROWS)


EMPLOYEE_MANAGERS: dict[int, int] = {
    employee.index: employee.manager_index
    for employee in EMPLOYEES
    if employee.manager_index is not None
}

UNIT_MANAGERS: dict[str, int] = {
    "MGMT": 1,
    "HRADM": 2,
    "DOCS": 4,
    "FIN": 11,
}


def employee_rows(
    organization_id: UUID,
    *,
    person_ids: dict[int, UUID],
    unit_ids: dict[str, UUID],
    position_ids: dict[int, UUID],
    schedule_ids: dict[int, UUID],
    employee_ids: dict[int, UUID],
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for employee in EMPLOYEES:
        manager_id = (
            employee_ids[employee.manager_index] if employee.manager_index is not None else None
        )
        rows.append(
            {
                "id": employee_ids[employee.index],
                "organization_id": organization_id,
                "person_id": person_ids[employee.index],
                "employee_no": employee.employee_no,
                "org_unit_id": unit_ids[employee.unit_code],
                "position_id": position_ids[employee.position_index],
                "manager_employee_id": manager_id,
                "status": employee.status,
                "hire_date": employee.hire_date,
                "probation_start_date": employee.probation_start_date,
                "probation_end_date": employee.probation_end_date,
                "termination_date": employee.termination_date,
                "termination_reason": employee.termination_reason,
                "fte": employee.fte,
                "schedule_id": schedule_ids[employee.schedule_index],
                "created_at": CREATED_AT,
                "updated_at": CREATED_AT,
                "version": 0,
            }
        )
    return rows


def contract_rows(
    organization_id: UUID,
    *,
    employee_ids: dict[int, UUID],
) -> list[dict[str, Any]]:
    return [
        {
            "id": contract_id(contract.index),
            "organization_id": organization_id,
            "employee_id": employee_ids[contract.employee_index],
            "contract_no": contract.contract_no,
            "contract_type": "cim",
            "term_type": contract.term_type,
            "start_date": contract.start_date,
            "end_date": contract.end_date,
            "probation_applies": True,
            "probation_months": Decimal("3.0"),
            "probation_end_date": contract.probation_end_date,
            "weekly_hours": contract.weekly_hours,
            "fte": contract.fte,
            "gross_salary": contract.gross_salary,
            "currency": "MDL",
            "signed_at": contract.signed_at,
            "effective_from": contract.start_date,
            "effective_to": None,
            "terminated_at": None,
            "termination_reason": None,
            "is_current": True,
            "created_at": CREATED_AT,
            "updated_at": CREATED_AT,
            "version": 0,
        }
        for contract in CONTRACTS
    ]
