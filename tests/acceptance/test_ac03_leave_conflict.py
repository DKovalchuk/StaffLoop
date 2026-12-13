"""AC-03 acceptance: coverage conflict and ranked alternatives.

The API scenarios bind the AC-03 Gherkin to the request boundary (T16b): a seeded coverage
conflict routes to the manager with three ranked alternatives, the manager inbox exposes the
same ranking and the manager selects alternative 2. Pure generator assertions that the API
does not serialise (hard-constraint re-computation, repeatable ranking) remain at the domain
boundary.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from staffloop.domain.absences.absence_type import AbsenceUnit
from staffloop.domain.availability.alternatives import generate_alternatives
from staffloop.domain.availability.coverage import compute_coverage
from staffloop.domain.availability.duration import calculate_duration
from staffloop.domain.availability.intervals import ProjectedAbsence
from staffloop.domain.policy.trace import AlternativesAttachment
from staffloop.domain.shared.value_objects import DateRange
from tests.acceptance.request_api import (
    EMPLOYEE,
    MANAGER,
    client_for,
    headers,
    login,
    read_trace,
    submit,
)
from tests.integration.support import MigratedDb
from tests.support.alternatives_fixtures import alternatives_context
from tests.support.policy_fixtures import evaluate, snapshot

pytestmark = pytest.mark.acceptance


def _attachment() -> AlternativesAttachment:
    result = generate_alternatives(alternatives_context())
    return AlternativesAttachment(
        items=tuple(item.to_payload() for item in result.items),
        complete=result.complete,
        reason_code=result.reason_code,
    )


def test_ac03_a_coverage_conflict_routes_to_the_manager_with_three_alternatives() -> None:
    trace = evaluate(snapshot=snapshot(**{"coverage.ok": False}), alternatives=_attachment())

    assert trace.request_status.value == "pending_manager"
    assert trace.matched_rule_id == "leave_approval@1:conflict_coverage"
    assert trace.reason_code == "COVERAGE_CONFLICT"
    assert len(trace.alternatives.items) == 3
    assert [item["rank"] for item in trace.alternatives.items] == [1, 2, 3]
    assert trace.alternatives.complete is True


def test_ac03_every_alternative_satisfies_the_hard_constraints() -> None:
    context = alternatives_context()
    trace = evaluate(snapshot=snapshot(**{"coverage.ok": False}), alternatives=_attachment())

    for item in trace.alternatives.items:
        period = DateRange(
            date.fromisoformat(str(item["start_on"])),
            date.fromisoformat(str(item["end_on"])),
        )
        duration = calculate_duration(
            period,
            context.request.charged_unit,
            context.schedule,
            context.calendar,
        )
        coverage = compute_coverage(
            period=period,
            requirements=context.coverage_requirements,
            employees=context.coverage_employees,
            absences=context.existing_absences,
            calendar=context.calendar,
            candidate=ProjectedAbsence(
                employee_id=context.request.employee_id,
                unit=AbsenceUnit.CALENDAR_DAYS,
                period=period,
            ),
        )
        assert duration.charged_amount == context.request.charged_amount
        assert coverage.ok is True
        assert coverage.shortfall == 0
        assert item["coverage_slack"] >= 0
        assert item["rank"] in (1, 2, 3)


def test_ac03_the_alternative_ranking_is_deterministic() -> None:
    first = evaluate(snapshot=snapshot(**{"coverage.ok": False}), alternatives=_attachment())
    second = evaluate(snapshot=snapshot(**{"coverage.ok": False}), alternatives=_attachment())

    assert first.alternatives.to_payload() == second.alternatives.to_payload()


def test_ac03_a_blackout_conflict_also_attaches_ranked_alternatives() -> None:
    trace = evaluate(snapshot=snapshot(**{"blackout.active": True}), alternatives=_attachment())

    assert trace.matched_rule_id == "leave_approval@1:conflict_blackout"
    assert trace.reason_code == "BLACKOUT_CONFLICT"
    assert len(trace.alternatives.items) == 3


def test_ac03_the_manager_selects_a_ranked_alternative() -> None:
    trace = evaluate(snapshot=snapshot(**{"coverage.ok": False}), alternatives=_attachment())
    selected = trace.alternatives.items[1]
    assert selected["rank"] == 2

    # Re-evaluate the selected dates: the three-day window passes every guard once coverage
    # is restored, so the engine can auto-approve it.
    starts_on = date.fromisoformat(str(selected["start_on"]))
    ends_on = date.fromisoformat(str(selected["end_on"]))
    re_evaluated = evaluate(
        snapshot=snapshot(
            **{
                "request.starts_on": starts_on,
                "request.ends_on": ends_on,
                "coverage.ok": True,
            }
        )
    )

    assert re_evaluated.outcome.value == "auto_approve"
    assert re_evaluated.request_status.value == "auto_approved"
    assert trace.alternatives.to_payload()["items"][1] == selected


def test_ac03_a_rule_without_an_alternatives_trigger_attaches_nothing() -> None:
    trace = evaluate(
        snapshot=snapshot(
            **{
                "request.absence_type": "unpaid",
                "request.charged_amount": Decimal("130"),
                "request.calendar_days": Decimal("130"),
            }
        ),
        alternatives=_attachment(),
    )

    assert trace.matched_rule_id == "leave_approval@1:unpaid_over_limit"
    assert trace.alternatives.items == ()


def test_ac03_a_coverage_conflict_routes_to_the_manager_with_three_alternatives_via_api(
    seeded: MigratedDb,
) -> None:
    with client_for(seeded) as client:
        csrf = login(client, EMPLOYEE)
        response = submit(client, csrf, "ac03-coverage-0001", "2026-07-22", "2026-07-24")

        assert response.status_code == 201, response.text
        body = response.json()
        assert body["request"]["status"] == "pending_manager"
        alternatives = body["evaluation"]["alternatives"]
        assert len(alternatives) == 3
        assert [item["rank"] for item in alternatives] == [1, 2, 3]
        assert all(item["coverage_ok"] is True for item in alternatives)
        assert all(item["reasons"] == ["COVERAGE_CONFLICT"] for item in alternatives)

        trace = read_trace(client, body["request"]["id"])
        assert trace["explanation"] == "COVERAGE_CONFLICT"
        assert trace["outcome"] == "require_manager"
        assert trace["facts"]["coverage.ok"] is False
        assert any(
            rule["rule_id"] == "conflict_coverage" and rule["matched"] is True
            for rule in trace["rules_evaluated"]
        )

        login(client, MANAGER)
        inbox = client.get("/api/v1/manager/inbox")
        assert inbox.status_code == 200, inbox.text
        item = next(
            entry
            for entry in inbox.json()["items"]
            if entry["request"]["id"] == body["request"]["id"]
        )
        assert [alternative["rank"] for alternative in item["alternatives"]] == [1, 2, 3]
        assert [alternative["date_range"] for alternative in item["alternatives"]] == [
            alternative["date_range"] for alternative in alternatives
        ]


def test_ac03_the_manager_selects_a_ranked_alternative_via_api(seeded: MigratedDb) -> None:
    with client_for(seeded) as client:
        csrf = login(client, EMPLOYEE)
        created = submit(client, csrf, "ac03-select-0001", "2026-07-22", "2026-07-24")
        assert created.status_code == 201, created.text
        body = created.json()
        selected = body["evaluation"]["alternatives"][1]

        manager_csrf = login(client, MANAGER)
        decided = client.post(
            f"/api/v1/manager/requests/{body['request']['id']}/decide",
            json={
                "decision": "approve",
                "comment": "coverage exception approved",
                "alternative_id": selected["id"],
                "expected_version": body["request"]["version"],
            },
            headers=headers(manager_csrf, "ac03-select-decide-0001"),
        )
        assert decided.status_code == 200, decided.text
        decided_body = decided.json()
        assert decided_body["request"]["status"] == "materialized"
        assert decided_body["request"]["date_range"] == selected["date_range"]
        assert decided_body["selected_alternative"]["rank"] == selected["rank"]
