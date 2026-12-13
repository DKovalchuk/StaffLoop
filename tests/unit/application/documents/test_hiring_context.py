from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from uuid import uuid4

import pytest

from staffloop.application.documents.hiring import _cim_context, _offer_context

pytestmark = pytest.mark.unit


def offer_payload() -> dict[str, object]:
    return {
        "candidate_id": uuid4(),
        "offer_no": "OF-2026-0001",
        "term_type": "indefinite",
        "start_date": date(2026, 7, 6),
        "end_date": None,
        "probation_end_date": date(2026, 10, 6),
        "expires_at": datetime(2026, 7, 1, 17, 0),
        "salary_amount": Decimal("15000.00"),
        "currency": "MDL",
        "first_name": "Elena",
        "last_name": "Rusu",
        "email": "elena.rusu@example.invalid",
        "position": "Backend Developer",
        "org_unit": "Technology",
        "legal_name": "Demo SRL",
        "idno": "1000000000001",
        "schedule_name": "Standard weekly",
        "schedule_kind": "weekly",
        "weekly_hours": Decimal("40.00"),
        "manager_first": "Ana",
        "manager_last": "Popescu",
    }


def cim_payload() -> dict[str, object]:
    return {
        "employee_no": "E-0007",
        "hire_date": date(2026, 7, 6),
        "first_name": "Elena",
        "last_name": "Rusu",
        "middle_name": None,
        "national_id": "1000000000001",
        "birth_date": date(1995, 4, 2),
        "address": "Chisinau",
        "contract_no": "CIM-2026-0007",
        "term_type": "indefinite",
        "start_date": date(2026, 7, 6),
        "end_date": None,
        "probation_months": Decimal("3.0"),
        "weekly_hours": Decimal("40.00"),
        "fte": Decimal("1.00"),
        "gross_salary": Decimal("15000.00"),
        "currency": "MDL",
        "position": "Backend Developer",
        "org_unit": "Technology",
        "legal_name": "Demo SRL",
        "idno": "1000000000001",
        "schedule_kind": "weekly",
        "schedule_weekly_hours": Decimal("40.00"),
    }


def test_offer_context_formats_money_dates_and_signature() -> None:
    context = _offer_context(offer_payload())

    assert context["candidate"]["full_name"] == "Rusu Elena"
    assert context["offer"]["salary"] == "15 000,00 MDL"
    assert context["offer"]["start_date"] == "06.07.2026"
    assert context["offer"]["reporting_to"] == "Popescu Ana"
    assert context["signature"]["employee"] == "Rusu Elena"


def test_cim_context_formats_contract_values() -> None:
    context = _cim_context(cim_payload())

    assert context["employee"]["full_name"] == "Rusu Elena"
    assert context["employee"]["employee_no"] == "E-0007"
    assert context["contract"]["gross_salary"] == "15 000,00 MDL"
    assert context["contract"]["fte"] == "1,0"
    assert context["contract"]["annual_leave_days"] == "28"
    assert context["schedule"]["weekly_hours"] == "40,0"
