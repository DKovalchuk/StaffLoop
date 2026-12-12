"""Veto window and veto authorization (SPEC/15 section 10, §10.7 golden vectors)."""

from __future__ import annotations

from datetime import date, datetime
from zoneinfo import ZoneInfo

import pytest

from staffloop.domain.policy.errors import PolicyValidationError
from staffloop.domain.policy.veto import (
    ExistingVeto,
    VetoAttempt,
    VetoCode,
    VetoState,
    build_veto_window,
    evaluate_veto,
)

pytestmark = pytest.mark.unit

CHISINAU = ZoneInfo("Europe/Chisinau")
DECIDED_AT = datetime(2026, 3, 2, 10, 0, tzinfo=CHISINAU)


def _attempt(
    *,
    decided_at: datetime = DECIDED_AT,
    now: datetime = datetime(2026, 3, 3, 9, 59, 59, tzinfo=CHISINAU),
    starts_on: date = date(2026, 3, 10),
    status: str = "auto_approved",
    actor_employee_id: str = "EMP-0004",
    actor_role: str = "manager",
    requester_employee_id: str = "EMP-0005",
    assigned_approver_ids: tuple[str, ...] = ("EMP-0004",),
    reason: str | None = "Coverage risk",
    existing: ExistingVeto | None = None,
) -> VetoAttempt:
    return VetoAttempt(
        decided_at=decided_at,
        now=now,
        starts_on=starts_on,
        status=status,
        actor_employee_id=actor_employee_id,
        actor_role=actor_role,
        requester_employee_id=requester_employee_id,
        assigned_approver_ids=assigned_approver_ids,
        reason=reason,
        existing=existing,
    )


def test_a_veto_inside_the_window_is_allowed() -> None:
    decision = evaluate_veto(_attempt())

    assert decision.allowed is True
    assert decision.code is VetoCode.ALLOWED
    assert decision.veto_until == datetime(2026, 3, 3, 10, 0, tzinfo=CHISINAU)
    assert decision.idempotent is False


def test_at_exactly_veto_until_the_window_is_closed() -> None:
    decision = evaluate_veto(_attempt(now=datetime(2026, 3, 3, 10, 0, 0, tzinfo=CHISINAU)))

    assert decision.allowed is False
    assert decision.code is VetoCode.VETO_WINDOW_CLOSED


def test_a_veto_after_the_local_start_is_refused() -> None:
    decision = evaluate_veto(
        _attempt(
            decided_at=datetime(2026, 3, 9, 10, 0, tzinfo=CHISINAU),
            now=datetime(2026, 3, 10, 0, 0, tzinfo=CHISINAU),
            starts_on=date(2026, 3, 10),
        )
    )

    assert decision.allowed is False
    assert decision.code is VetoCode.VETO_AFTER_START


def test_a_veto_by_an_unauthorized_role_is_refused() -> None:
    decision = evaluate_veto(_attempt(actor_role="accountant"))

    assert decision.allowed is False
    assert decision.code is VetoCode.VETO_NOT_AUTHORIZED


def test_a_requester_cannot_veto_their_own_request() -> None:
    decision = evaluate_veto(
        _attempt(actor_employee_id="EMP-0005", requester_employee_id="EMP-0005")
    )

    assert decision.allowed is False
    assert decision.code is VetoCode.VETO_NOT_AUTHORIZED


def test_a_manager_outside_the_assigned_approver_list_is_refused() -> None:
    decision = evaluate_veto(
        _attempt(actor_employee_id="EMP-0003", assigned_approver_ids=("EMP-0004",))
    )

    assert decision.allowed is False
    assert decision.code is VetoCode.VETO_NOT_AUTHORIZED


def test_a_veto_on_an_already_decided_request_is_refused() -> None:
    decision = evaluate_veto(_attempt(status="approved"))

    assert decision.allowed is False
    assert decision.code is VetoCode.VETO_NOT_AUTHORIZED


def test_the_same_veto_repeated_is_idempotent() -> None:
    decision = evaluate_veto(
        _attempt(existing=ExistingVeto(actor_id="EMP-0004", reason="Coverage risk"))
    )

    assert decision.allowed is True
    assert decision.idempotent is True
    assert decision.code is VetoCode.ALLOWED


def test_a_different_veto_reason_after_a_veto_conflicts() -> None:
    decision = evaluate_veto(
        _attempt(
            reason="A different reason",
            existing=ExistingVeto(actor_id="EMP-0004", reason="Coverage risk"),
        )
    )

    assert decision.allowed is False
    assert decision.code is VetoCode.VETO_ALREADY_RECORDED


def test_a_veto_requires_a_reason() -> None:
    decision = evaluate_veto(_attempt(reason=None))

    assert decision.allowed is False
    assert decision.code is VetoCode.VETO_REASON_REQUIRED


def test_the_trace_window_is_open_for_an_auto_approval() -> None:
    window = build_veto_window(eligible=True, decided_at=DECIDED_AT, starts_on=date(2026, 3, 16))

    assert window.eligible is True
    assert window.window_hours == 24
    assert window.state is VetoState.OPEN
    assert window.veto_until == datetime(2026, 3, 3, 10, 0, tzinfo=CHISINAU)
    assert window.to_payload() == {
        "eligible": True,
        "window_hours": 24,
        "veto_until": "2026-03-03T10:00:00+02:00",
        "state": "open",
        "vetoed_by": None,
        "reason": None,
    }


def test_a_non_eligible_outcome_has_no_veto_window() -> None:
    window = build_veto_window(eligible=False, decided_at=DECIDED_AT, starts_on=date(2026, 3, 16))

    assert window.eligible is False
    assert window.veto_until is None
    assert window.state is VetoState.NOT_ELIGIBLE


def test_a_window_is_closed_when_the_leave_has_already_started() -> None:
    window = build_veto_window(eligible=True, decided_at=DECIDED_AT, starts_on=date(2026, 3, 2))

    assert window.state is VetoState.CLOSED


def test_naive_instants_are_rejected() -> None:
    with pytest.raises(PolicyValidationError):
        build_veto_window(
            eligible=True,
            decided_at=datetime(2026, 3, 2, 10, 0),  # noqa: DTZ001
            starts_on=date(2026, 3, 16),
        )

    with pytest.raises(PolicyValidationError):
        evaluate_veto(_attempt(now=datetime(2026, 3, 3, 9, 0)))  # noqa: DTZ001


def test_the_window_hours_come_from_the_policy_configuration() -> None:
    inside = evaluate_veto(
        _attempt(now=datetime(2026, 3, 2, 10, 30, tzinfo=CHISINAU)), window_hours=1
    )
    closed = evaluate_veto(
        _attempt(now=datetime(2026, 3, 2, 11, 0, tzinfo=CHISINAU)), window_hours=1
    )

    assert inside.allowed is True
    assert closed.code is VetoCode.VETO_WINDOW_CLOSED


def test_the_eligible_roles_come_from_the_policy_configuration() -> None:
    manager = evaluate_veto(_attempt(), eligible_roles=frozenset({"director"}))
    director = evaluate_veto(
        _attempt(
            actor_employee_id="EMP-0001",
            actor_role="director",
            assigned_approver_ids=("EMP-0001",),
        ),
        eligible_roles=frozenset({"director"}),
    )

    assert manager.code is VetoCode.VETO_NOT_AUTHORIZED
    assert director.allowed is True


def test_the_eligible_statuses_come_from_the_policy_configuration() -> None:
    decision = evaluate_veto(_attempt(), eligible_statuses=frozenset({"materialized"}))

    assert decision.code is VetoCode.VETO_NOT_AUTHORIZED


def test_the_reason_can_be_optional_under_the_policy_configuration() -> None:
    decision = evaluate_veto(_attempt(reason=None), reason_required=False)

    assert decision.allowed is True


def test_a_zero_hour_window_is_closed() -> None:
    window = build_veto_window(
        eligible=True,
        decided_at=DECIDED_AT,
        starts_on=date(2026, 3, 16),
        window_hours=0,
    )

    assert window.state is VetoState.CLOSED


def test_the_policy_document_configuration_drives_the_veto() -> None:
    from dataclasses import replace

    from tests.support.policy_fixtures import V1

    director_only = replace(V1.veto, eligible_roles=frozenset({"director"}))
    manager_attempt = _attempt()
    director_attempt = _attempt(
        actor_employee_id="EMP-0001",
        actor_role="director",
        assigned_approver_ids=("EMP-0001",),
    )

    assert evaluate_veto(manager_attempt, config=director_only).code is VetoCode.VETO_NOT_AUTHORIZED
    assert evaluate_veto(director_attempt, config=director_only).allowed is True
