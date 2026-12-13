"""Request and Approval state machine (T06, SPEC/02_DOMAIN.yaml).

Every allowed transition, every forbidden transition, the SoD guard, terminal immutability and
the emitted domain events are pinned here before the application layer wires the aggregate.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from uuid import UUID

import pytest

from staffloop.domain.absences.absence_type import AbsenceUnit
from staffloop.domain.absences.request import (
    Approval,
    ApprovalStatus,
    Request,
    RequestStatus,
    RequestType,
)
from staffloop.domain.shared.errors import InvalidTransition, InvariantViolation

NOW = datetime(2026, 6, 15, 9, 0, tzinfo=UTC)
ORG_ID = UUID("01000000-0000-4000-8000-000000000001")
REQUEST_ID = UUID("14000000-0000-4000-8000-000000000101")
APPROVAL_ID = UUID("15000000-0000-4000-8000-000000000101")
POLICY_ID = UUID("0f000000-0000-4000-8000-000000000001")
TYPE_ID = UUID("0a000000-0000-4000-8000-000000000001")
EMPLOYEE_ID = UUID("06000000-0000-4000-8000-000000000005")
MANAGER_EMPLOYEE_ID = UUID("06000000-0000-4000-8000-000000000004")
REQUESTER_USER_ID = UUID("05000000-0000-4000-8000-000000000005")
MANAGER_USER_ID = UUID("05000000-0000-4000-8000-000000000004")
UNIT_ID = UUID("02000000-0000-4000-8000-000000000003")

pytestmark = pytest.mark.unit


def submit(**overrides: object) -> Request:
    values: dict[str, object] = {
        "request_id": REQUEST_ID,
        "organization_id": ORG_ID,
        "request_no": "REQ-2026-0101",
        "absence_type_id": TYPE_ID,
        "subject_employee_id": EMPLOYEE_ID,
        "requested_by_user_id": REQUESTER_USER_ID,
        "created_by_user_id": REQUESTER_USER_ID,
        "org_unit_id": UNIT_ID,
        "starts_on": date(2026, 8, 10),
        "ends_on": date(2026, 8, 12),
        "unit": AbsenceUnit.CALENDAR_DAYS,
        "days_count": Decimal("3"),
        "hours_count": Decimal("0"),
        "reason": "Family trip",
        "now": NOW,
    }
    values.update(overrides)
    return Request.submit_leave(**values)  # type: ignore[arg-type]


def pending_manager() -> Request:
    request = submit()
    request.apply_outcome(
        RequestStatus.PENDING_MANAGER,
        policy_id=POLICY_ID,
        policy_version=1,
        approver_user_id=MANAGER_USER_ID,
        approval_id=APPROVAL_ID,
        now=NOW,
    )
    return request


def auto_approved() -> Request:
    request = submit()
    request.apply_outcome(
        RequestStatus.AUTO_APPROVED,
        policy_id=POLICY_ID,
        policy_version=1,
        veto_until=NOW + timedelta(hours=24),
        now=NOW,
    )
    return request


def test_submit_leave_creates_submitted_request_with_event() -> None:
    request = submit()

    assert request.status is RequestStatus.SUBMITTED
    assert request.request_type is RequestType.ABSENCE
    assert request.days_count == Decimal("3")
    assert request.submitted_at == NOW
    assert request.approvals == ()
    events = request.pull_events()
    assert [event.event_type for event in events] == ["request.submitted"]
    assert events[0].payload["starts_on"] == "2026-08-10"
    assert events[0].aggregate_id == REQUEST_ID


def test_submit_rejects_inverted_dates() -> None:
    with pytest.raises(InvariantViolation) as raised:
        submit(starts_on=date(2026, 8, 13), ends_on=date(2026, 8, 12))

    assert raised.value.code == "request.period.invalid"


def test_submit_rejects_zero_charge() -> None:
    with pytest.raises(InvariantViolation) as raised:
        submit(days_count=Decimal("0"))

    assert raised.value.code == "request.charge.invalid"


def test_submit_rejects_non_positive_request_number() -> None:
    with pytest.raises(InvariantViolation) as raised:
        submit(request_no="")

    assert raised.value.code == "request.request_no.invalid"


def test_submit_rejects_hr_hours_without_quantity() -> None:
    with pytest.raises(InvariantViolation) as raised:
        submit(unit=AbsenceUnit.HOURS, days_count=Decimal("0"), hours_count=Decimal("0"))

    assert raised.value.code == "request.charge.invalid"


def test_auto_approve_sets_veto_window_without_approval_row() -> None:
    request = auto_approved()

    assert request.status is RequestStatus.AUTO_APPROVED
    assert request.veto_until == NOW + timedelta(hours=24)
    assert request.approvals == ()
    assert [event.event_type for event in request.pull_events()] == [
        "request.submitted",
        "request.auto_approved",
    ]


def test_auto_approve_requires_a_veto_deadline() -> None:
    request = submit()

    with pytest.raises(InvariantViolation) as raised:
        request.apply_outcome(
            RequestStatus.AUTO_APPROVED,
            policy_id=POLICY_ID,
            policy_version=1,
            now=NOW,
        )

    assert raised.value.code == "request.veto_until.required"


def test_pending_manager_creates_one_pending_approval_and_routes() -> None:
    request = pending_manager()

    assert request.status is RequestStatus.PENDING_MANAGER
    assert request.current_approver_user_id == MANAGER_USER_ID
    assert len(request.approvals) == 1
    approval = request.approvals[0]
    assert approval.status is ApprovalStatus.PENDING
    assert approval.step_no == 1
    assert approval.approver_user_id == MANAGER_USER_ID
    assert [event.event_type for event in request.pull_events()] == [
        "request.submitted",
        "request.routed",
        "approval.requested",
    ]


def test_pending_outcome_requires_an_approver() -> None:
    request = submit()

    with pytest.raises(InvariantViolation) as raised:
        request.apply_outcome(
            RequestStatus.PENDING_DIRECTOR,
            policy_id=POLICY_ID,
            policy_version=1,
            now=NOW,
        )

    assert raised.value.code == "request.approver.required"


def test_auto_approval_cannot_assign_the_requester_as_approver() -> None:
    request = submit()

    with pytest.raises(InvariantViolation) as raised:
        request.apply_outcome(
            RequestStatus.PENDING_MANAGER,
            policy_id=POLICY_ID,
            policy_version=1,
            approver_user_id=REQUESTER_USER_ID,
            now=NOW,
        )

    assert raised.value.code == "request.approval.self"


def test_outcome_cannot_be_applied_twice() -> None:
    request = pending_manager()

    with pytest.raises(InvalidTransition) as raised:
        request.apply_outcome(
            RequestStatus.PENDING_DIRECTOR,
            policy_id=POLICY_ID,
            policy_version=1,
            approver_user_id=MANAGER_USER_ID,
            now=NOW,
        )

    assert raised.value.code == "request.outcome.invalid_source"


def test_approve_closes_the_pending_step_and_emits_events() -> None:
    request = pending_manager()
    request.pull_events()

    request.approve(now=NOW + timedelta(hours=2), approver_user_id=MANAGER_USER_ID, comment="ok")

    assert request.status is RequestStatus.APPROVED
    assert request.decided_at == NOW + timedelta(hours=2)
    assert request.decision_note == "ok"
    assert request.approvals[0].status is ApprovalStatus.APPROVED
    assert request.approvals[0].decided_at == NOW + timedelta(hours=2)
    assert [event.event_type for event in request.pull_events()] == [
        "request.approved",
        "approval.approved",
    ]


def test_self_approval_is_refused() -> None:
    request = pending_manager()

    with pytest.raises(InvalidTransition) as raised:
        request.approve(
            now=NOW + timedelta(hours=1),
            approver_user_id=REQUESTER_USER_ID,
            comment="self",
        )

    assert raised.value.code == "request.approval.self"
    assert request.status is RequestStatus.PENDING_MANAGER


def test_wrong_approver_is_refused() -> None:
    request = pending_manager()

    with pytest.raises(InvalidTransition) as raised:
        request.approve(
            now=NOW + timedelta(hours=1),
            approver_user_id=UUID(int=99),
            comment="wrong",
        )

    assert raised.value.code == "request.approval.not_current"


def test_reject_requires_a_reason() -> None:
    request = pending_manager()

    with pytest.raises(InvariantViolation) as raised:
        request.reject(
            now=NOW + timedelta(hours=1),
            approver_user_id=MANAGER_USER_ID,
            comment=" ",
        )

    assert raised.value.code == "request.reject.comment_required"
    assert request.status is RequestStatus.PENDING_MANAGER


def test_reject_marks_the_request_terminal() -> None:
    request = pending_manager()
    request.pull_events()

    request.reject(
        now=NOW + timedelta(hours=1),
        approver_user_id=MANAGER_USER_ID,
        comment="Coverage cannot be met",
    )

    assert request.status is RequestStatus.REJECTED
    assert request.approvals[0].status is ApprovalStatus.REJECTED
    assert [event.event_type for event in request.pull_events()] == [
        "request.rejected",
        "approval.rejected",
    ]


def test_terminal_request_cannot_be_approved_or_cancelled() -> None:
    request = pending_manager()
    request.reject(now=NOW + timedelta(hours=1), approver_user_id=MANAGER_USER_ID, comment="no")

    with pytest.raises(InvalidTransition) as raised:
        request.approve(
            now=NOW + timedelta(hours=2),
            approver_user_id=MANAGER_USER_ID,
            comment="late",
        )
    assert raised.value.code == "request.terminal"

    with pytest.raises(InvalidTransition) as raised:
        request.cancel(now=NOW + timedelta(hours=2), reason="late")
    assert raised.value.code == "request.terminal"


def test_veto_inside_the_window_reverses_the_auto_approval() -> None:
    request = auto_approved()
    request.pull_events()

    request.veto(
        now=NOW + timedelta(hours=1),
        actor_user_id=MANAGER_USER_ID,
        reason="Coverage risk",
    )

    assert request.status is RequestStatus.VETOED
    assert request.vetoed_at == NOW + timedelta(hours=1)
    assert request.decision_note == "Coverage risk"
    assert [event.event_type for event in request.pull_events()] == ["request.vetoed"]


def test_veto_at_the_deadline_is_closed() -> None:
    request = auto_approved()
    deadline = request.veto_until
    assert deadline is not None

    with pytest.raises(InvalidTransition) as raised:
        request.veto(
            now=deadline,
            actor_user_id=MANAGER_USER_ID,
            reason="too late",
        )

    assert raised.value.code == "request.veto.window_closed"


def test_veto_requires_a_reason_and_a_non_requester() -> None:
    request = auto_approved()

    with pytest.raises(InvariantViolation) as raised:
        request.veto(now=NOW + timedelta(hours=1), actor_user_id=MANAGER_USER_ID, reason="")
    assert raised.value.code == "request.veto.reason_required"

    with pytest.raises(InvalidTransition) as raised:
        request.veto(
            now=NOW + timedelta(hours=1),
            actor_user_id=REQUESTER_USER_ID,
            reason="self veto",
        )
    assert raised.value.code == "request.veto.self"


def test_materialization_records_the_instant_and_transitions_approved_requests() -> None:
    request = pending_manager()
    request.approve(now=NOW + timedelta(hours=1), approver_user_id=MANAGER_USER_ID, comment="ok")
    request.pull_events()

    request.record_materialization(now=NOW + timedelta(hours=2))

    assert request.status is RequestStatus.MATERIALIZED
    assert request.materialized_at == NOW + timedelta(hours=2)
    assert [event.event_type for event in request.pull_events()] == ["request.materialized"]


def test_auto_approved_materialization_keeps_the_veto_eligible_status() -> None:
    request = auto_approved()
    request.pull_events()

    request.record_materialization(now=NOW + timedelta(hours=1))

    assert request.status is RequestStatus.AUTO_APPROVED
    assert request.materialized_at == NOW + timedelta(hours=1)
    assert [event.event_type for event in request.pull_events()] == ["request.materialized"]


def test_record_only_sick_request_has_no_approval() -> None:
    request = submit()
    request.apply_outcome(
        RequestStatus.RECORDED,
        policy_id=POLICY_ID,
        policy_version=1,
        now=NOW,
    )
    request.record_materialization(now=NOW + timedelta(minutes=1))

    assert request.status is RequestStatus.RECORDED
    assert request.approvals == ()
    assert request.materialized_at == NOW + timedelta(minutes=1)


def test_close_and_cancel_terminal_transitions() -> None:
    request = submit()
    request.apply_outcome(RequestStatus.RECORDED, policy_id=POLICY_ID, policy_version=1, now=NOW)
    request.pull_events()
    request.close(now=NOW + timedelta(days=5))

    assert request.status is RequestStatus.CLOSED
    assert request.closed_at == NOW + timedelta(days=5)
    assert [event.event_type for event in request.pull_events()] == ["request.closed"]

    pending = pending_manager()
    pending.pull_events()
    pending.cancel(now=NOW + timedelta(hours=1), reason="changed plans")
    assert pending.status is RequestStatus.CANCELLED
    assert pending.cancelled_at == NOW + timedelta(hours=1)
    assert [event.event_type for event in pending.pull_events()] == ["request.cancelled"]


def test_approval_cannot_be_decided_twice() -> None:
    approval = Approval.create_pending(
        approval_id=APPROVAL_ID,
        request_id=REQUEST_ID,
        step_no=1,
        approver_user_id=MANAGER_USER_ID,
        now=NOW,
    )
    approval.approve(now=NOW + timedelta(hours=1))

    with pytest.raises(InvalidTransition) as raised:
        approval.reject(now=NOW + timedelta(hours=2), comment="no")
    assert raised.value.code == "approval.status.terminal"


def test_reconstitute_preserves_identity_and_version() -> None:
    request = submit()
    restored = Request.reconstitute(
        id=request.id,
        version=3,
        organization_id=request.organization_id,
        request_no=request.request_no,
        request_type=request.request_type,
        absence_type_id=request.absence_type_id,
        subject_employee_id=request.subject_employee_id,
        requested_by_user_id=request.requested_by_user_id,
        created_by_user_id=request.created_by_user_id,
        org_unit_id=request.org_unit_id,
        starts_on=request.starts_on,
        ends_on=request.ends_on,
        unit=request.unit,
        days_count=request.days_count,
        hours_count=request.hours_count,
        status=RequestStatus.SUBMITTED,
        policy_id=None,
        policy_version=None,
        current_approver_user_id=None,
        submitted_at=request.submitted_at,
        decided_at=None,
        materialized_at=None,
        closed_at=None,
        cancelled_at=None,
        vetoed_at=None,
        veto_until=None,
        reason=request.reason,
        decision_note=None,
        approvals=(),
        created_at=request.created_at,
        updated_at=request.updated_at,
    )

    assert restored.id == request.id
    assert restored.version == 3
    assert restored.pull_events() == ()


def test_resignation_request_is_an_inbox_row_without_absence_fields() -> None:
    request = Request.submit_resignation(
        request_id=REQUEST_ID,
        organization_id=ORG_ID,
        request_no="REQ-2026-0102",
        subject_employee_id=EMPLOYEE_ID,
        requested_by_user_id=REQUESTER_USER_ID,
        created_by_user_id=REQUESTER_USER_ID,
        org_unit_id=UNIT_ID,
        now=NOW,
        reason="Relocation",
    )

    assert request.request_type is RequestType.RESIGNATION
    assert request.status is RequestStatus.SUBMITTED
    assert request.absence_type_id is None
    assert request.starts_on is None
    assert [event.event_type for event in request.pull_events()] == ["request.submitted"]
