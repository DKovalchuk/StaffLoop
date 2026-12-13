"""Unit tests for the P08a requisition board view helpers (T17)."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from uuid import UUID
from zoneinfo import ZoneInfo

import pytest

from staffloop.application.hiring.views import requisition_status
from staffloop.domain.hiring.requisition import Requisition
from staffloop.domain.people.contract import ContractTerm
from staffloop.domain.shared.value_objects import Fte, Money

pytestmark = pytest.mark.unit

LOCAL = ZoneInfo("Europe/Chisinau")
OPENED_AT = datetime(2026, 5, 19, 16, 0, tzinfo=LOCAL)
CLOSED_AT = datetime(2026, 6, 10, 9, 0, tzinfo=LOCAL)


def _requisition(
    *,
    opened_at: datetime | None,
    closed_at: datetime | None = None,
    filled_at: datetime | None = None,
) -> Requisition:
    return Requisition.reconstitute(
        id=UUID("18000000-0000-4000-8000-000000000001"),
        version=0,
        organization_id=UUID("01000000-0000-4000-8000-000000000001"),
        org_unit_id=UUID("02000000-0000-4000-8000-000000000005"),
        position_id=UUID("03000000-0000-4000-8000-000000000014"),
        code="VAC-2026-001",
        title="Backend Developer",
        headcount=1,
        term_type=ContractTerm.INDEFINITE,
        fte=Fte(Decimal("1.0")),
        salary_min=Money(amount=Decimal("13000.00")),
        salary_max=Money(amount=Decimal("15500.00")),
        reason="New product stream needs a backend engineer",
        hiring_manager_employee_id=UUID("06000000-0000-4000-8000-000000000004"),
        requested_by_user_id=UUID("07000000-0000-4000-8000-000000000001"),
        target_start_date=date(2026, 7, 6),
        created_at=OPENED_AT,
        updated_at=OPENED_AT,
        opened_at=opened_at,
        closed_at=closed_at,
        filled_at=filled_at,
    )


@pytest.mark.parametrize(
    ("opened_at", "closed_at", "filled_at", "expected"),
    [
        (None, None, None, "draft"),
        (OPENED_AT, None, None, "open"),
        (OPENED_AT, CLOSED_AT, CLOSED_AT, "filled"),
        (OPENED_AT, CLOSED_AT, None, "closed"),
    ],
)
def test_requisition_status_is_derived_from_the_aggregate_timestamps(
    opened_at: datetime | None,
    closed_at: datetime | None,
    filled_at: datetime | None,
    expected: str,
) -> None:
    requisition = _requisition(opened_at=opened_at, closed_at=closed_at, filled_at=filled_at)
    assert requisition_status(requisition) == expected
