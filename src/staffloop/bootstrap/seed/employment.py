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
