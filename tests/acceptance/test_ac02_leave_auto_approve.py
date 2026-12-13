"""AC-02 acceptance: leave auto-approve and the manager veto window.

The API scenarios bind the AC-02 Gherkin to the request boundary (T16b): auto-approval,
trace evidence, manager routing, veto reversal, balance restoration and idempotent replay.
Pure policy assertions that the API does not serialise (veto window, trace projections) remain
at the policy-engine boundary.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import text

from staffloop.bootstrap.seed.personas import user_id
from staffloop.domain.policy.trace import AlternativesAttachment
from staffloop.domain.policy.veto import VetoAttempt, VetoCode, VetoState, evaluate_veto
from tests.acceptance.request_api import (
    EMPLOYEE,
    MANAGER,
    annual_balance,
    client_for,
    headers,
    login,
    read_trace,
    submit,
)
from tests.integration.support import MigratedDb
from tests.support.policy_fixtures import (
    EVALUATED_AT,
    V1,
    evaluate,
    snapshot,
)

pytestmark = pytest.mark.acceptance


def test_ac02_a_three_day_annual_request_is_auto_approved() -> None:
    trace = evaluate()

    assert trace.request_status.value == "auto_approved"
    assert trace.outcome.value == "auto_approve"
    assert trace.matched_rule_id == "leave_approval@1:annual_auto"
    assert trace.reason_code == "AUTO_APPROVED_ANNUAL"
    assert trace.policy_version == 1
    assert trace.facts.facts_hash
    assert trace.is_self_approval is False


def test_ac02_the_trace_records_policy_version_facts_and_matched_rules() -> None:
    trace = evaluate()
    payload = trace.to_payload()

    assert payload["policy_version"] == 1
    assert payload["facts_hash"] == trace.facts.facts_hash
    assert payload["rules_evaluated"][-1] == {
        "rule_id": "annual_auto",
        "priority": 900,
        "matched": True,
        "nodes_evaluated": 11,
    }
    assert payload["projections"]["is_self_approval"] is False
    assert payload["projections"]["policy_version"] == 1


def test_ac02_the_manager_veto_window_is_open_for_24_hours() -> None:
    trace = evaluate()

    assert trace.veto.eligible is True
    assert trace.veto.state is VetoState.OPEN
    assert trace.veto.window_hours == 24
    assert trace.veto.veto_until is not None
    assert (trace.veto.veto_until - EVALUATED_AT).total_seconds() == 24 * 3600


def test_ac02_a_manager_veto_inside_the_window_is_accepted() -> None:
    trace = evaluate()
    attempt = VetoAttempt(
        decided_at=EVALUATED_AT,
        now=EVALUATED_AT,
        starts_on=date(2026, 3, 16),
        status=trace.request_status.value,
        actor_employee_id="EMP-0004",
        actor_role="manager",
        requester_employee_id="EMP-0005",
        assigned_approver_ids=trace.approver_selector.chain,
        reason="Coverage risk around the release",
    )

    decision = evaluate_veto(attempt)

    assert decision.allowed is True
    assert decision.code is VetoCode.ALLOWED
    # The original DecisionTrace is append-only; the veto is a new audit entry in T06.
    assert trace.to_payload()["outcome"] == "auto_approve"


def test_ac02_a_four_day_request_needs_a_manager_and_materialises_nothing() -> None:
    trace = evaluate(
        snapshot=snapshot(
            **{
                "request.charged_amount": Decimal("4"),
                "request.calendar_days": Decimal("4"),
            }
        )
    )

    assert trace.request_status.value == "pending_manager"
    assert trace.outcome.value == "require_manager"
    assert trace.reason_code == "ANNUAL_REQUIRES_MANAGER"
    assert trace.matched_rule_id == "leave_approval@1:annual_manager"
    assert trace.required_role == "manager"
    assert trace.approver_selector.current_approver_id == "EMP-0004"
    assert trace.veto.eligible is False


def test_ac02_an_auto_approval_ignores_alternatives() -> None:
    alternatives = AlternativesAttachment(items=({"alternative_id": "ALT-X"},))
    trace = evaluate(alternatives=alternatives)

    assert trace.outcome.value == "auto_approve"
    assert trace.alternatives.items == ()


def test_ac02_the_2026_policy_is_the_recorded_version() -> None:
    trace = evaluate()

    assert V1.version == trace.policy_version
    assert trace.policy_effective_from.isoformat() == "2026-01-01"
    assert trace.evaluated_at == EVALUATED_AT
    assert trace.evaluated_at.utcoffset() is not None


def test_ac02_a_three_day_annual_request_is_auto_approved_via_api(seeded: MigratedDb) -> None:
    with client_for(seeded) as client:
        csrf = login(client, EMPLOYEE)
        response = submit(client, csrf, "ac02-auto-0001", "2026-08-10", "2026-08-12")

        assert response.status_code == 201, response.text
        body = response.json()
        assert body["request"]["status"] == "auto_approved"
        assert body["evaluation"]["outcome"] == "auto_approve"
        assert body["evaluation"]["alternatives"] == []
        assert body["request"]["absence_id"] is not None

        trace = read_trace(client, body["request"]["id"])
        assert trace["policy_version"] == 1
        assert trace["facts_hash"]
        assert trace["outcome"] == "auto_approve"
        assert trace["explanation"] == "AUTO_APPROVED_ANNUAL"
        assert trace["facts"]["policy.version"] == 1
        assert trace["facts"]["policy.effective_from"] == "2026-01-01"
        assert trace["facts"]["request.absence_type"] == "annual"
        assert any(
            rule["rule_id"] == "annual_auto" and rule["matched"] is True
            for rule in trace["rules_evaluated"]
        )


def test_ac02_a_four_day_request_routes_to_the_manager_via_api(seeded: MigratedDb) -> None:
    with client_for(seeded) as client:
        csrf = login(client, EMPLOYEE)
        response = submit(client, csrf, "ac02-manager-0001", "2026-08-17", "2026-08-20")

        assert response.status_code == 201, response.text
        body = response.json()
        assert body["request"]["status"] == "pending_manager"
        assert body["request"]["absence_id"] is None
        assert body["request"]["current_approver_user_id"] == str(user_id(MANAGER))
        assert body["evaluation"]["outcome"] == "require_manager"
        trace = read_trace(client, body["request"]["id"])
        assert trace["explanation"] == "ANNUAL_REQUIRES_MANAGER"


def test_ac02_a_manager_veto_reverses_the_absence_and_restores_the_balance(
    seeded: MigratedDb,
) -> None:
    before = annual_balance(seeded)
    with client_for(seeded) as client:
        csrf = login(client, EMPLOYEE)
        created = submit(client, csrf, "ac02-veto-0001", "2026-08-10", "2026-08-12")
        assert created.status_code == 201, created.text
        body = created.json()
        assert body["request"]["status"] == "auto_approved"
        absence_id = body["request"]["absence_id"]
        assert absence_id is not None

        manager_csrf = login(client, MANAGER)
        vetoed = client.post(
            f"/api/v1/manager/requests/{body['request']['id']}/decide",
            json={
                "decision": "veto",
                "comment": "coverage risk",
                "expected_version": body["request"]["version"],
            },
            headers=headers(manager_csrf, "ac02-veto-decide-0001"),
        )
        assert vetoed.status_code == 200, vetoed.text
        assert vetoed.json()["request"]["status"] == "vetoed"

        # The original trace is append-only and keeps the auto-approve outcome.
        trace = read_trace(client, body["request"]["id"])
        assert trace["outcome"] == "auto_approve"

    with seeded.engine.connect() as connection:
        absence_status = connection.execute(
            text("SELECT status FROM absences WHERE id = :id"), {"id": absence_id}
        ).scalar_one()
    assert absence_status == "cancelled"
    assert annual_balance(seeded) == before


def test_ac02_a_replayed_acceptance_does_not_duplicate_the_request(
    seeded: MigratedDb,
) -> None:
    with client_for(seeded) as client:
        csrf = login(client, EMPLOYEE)
        first = submit(client, csrf, "ac02-replay-0001", "2026-08-10", "2026-08-12")
        replay = submit(client, csrf, "ac02-replay-0001", "2026-08-10", "2026-08-12")

        assert first.status_code == 201, first.text
        assert replay.status_code == 201, replay.text
        assert replay.headers.get("Idempotency-Replayed") == "true"
        assert replay.json()["request"]["id"] == first.json()["request"]["id"]
