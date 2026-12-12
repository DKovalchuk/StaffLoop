"""Request/Approval edge branches not exercised by the main state-machine test."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from uuid import UUID, uuid4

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

pytestmark = pytest.mark.unit

NOW = datetime(2026, 6, 15, 9, 0, tzinfo=UTC)
ORG_ID = UUID("01000000-0000-4000-8000-000000000001")
POLICY_ID = UUID("0f000000-0000-4000-8000-000000000001")
TYPE_ID = UUID("0a000000-0000-4000-8000-000000000001")
EMPLOYEE_ID = UUID("06000000-0000-4000-8000-000000000005")
USER_ID = UUID("05000000-0000-4000-8000-000000000005")
MANAGER_ID = UUID("05000000-0000-4000-8000-000000000004")
UNIT_ID = UUID("02000000-0000-4000-8000-000000000003")


def submitted(**overrides: object) -> Request:
    values: dict[str, object] = {
        "request_id": uuid4(),
        "organization_id": ORG_ID,
        "request_no": "REQ-EDGE-1",
        "subject_employee_id": EMPLOYEE_ID,
        "requested_by_user_id": USER_ID,
        "created_by_user_id": USER_ID,
        "org_unit_id": UNIT_ID,
        "starts_on": date(2026, 8, 10),
        "ends_on": date(2026, 8, 12),
        "unit": AbsenceUnit.CALENDAR_DAYS,
        "days_count": Decimal("3"),
        "now": NOW,
        "absence_type_id": TYPE_ID,
    }
    values.update(overrides)
    return Request.submit_leave(**values)  # type: ignore[arg-type]


def pending() -> Request:
    request = submitted()
    request.apply_outcome(
        RequestStatus.PENDING_MANAGER,
        policy_id=POLICY_ID,
        policy_version=1,
        approver_user_id=MANAGER_ID,
        now=NOW,
    )
    return request


def test_request_post_init_rejects_invalid_shapes() -> None:
    with pytest.raises(InvariantViolation):
        Request(
            id=uuid4(),
            organization_id=ORG_ID,
            request_no="",
            request_type=RequestType.ABSENCE,
            subject_employee_id=EMPLOYEE_ID,
            requested_by_user_id=USER_ID,
            created_by_user_id=USER_ID,
            org_unit_id=UNIT_ID,
            status=RequestStatus.DRAFT,
            created_at=NOW,
            updated_at=NOW,
        )
    with pytest.raises(InvariantViolation):
        Request(
            id=uuid4(),
            organization_id=ORG_ID,
            request_no="REQ",
            request_type=RequestType.ABSENCE,
            subject_employee_id=EMPLOYEE_ID,
            requested_by_user_id=USER_ID,
            created_by_user_id=USER_ID,
            org_unit_id=UNIT_ID,
            status=RequestStatus.DRAFT,
            starts_on=date(2026, 8, 10),
            ends_on=date(2026, 8, 12),
            unit=AbsenceUnit.CALENDAR_DAYS,
            days_count=Decimal("3"),
            policy_id=POLICY_ID,
            policy_version=None,
            created_at=NOW,
            updated_at=NOW,
        )
    with pytest.raises(InvariantViolation):
        Request(
            id=uuid4(),
            organization_id=ORG_ID,
            request_no="REQ",
            request_type=RequestType.ABSENCE,
            subject_employee_id=EMPLOYEE_ID,
            requested_by_user_id=USER_ID,
            created_by_user_id=USER_ID,
            org_unit_id=UNIT_ID,
            status=RequestStatus.SUBMITTED,
            absence_type_id=TYPE_ID,
            starts_on=date(2026, 8, 10),
            ends_on=date(2026, 8, 12),
            unit=AbsenceUnit.CALENDAR_DAYS,
            days_count=Decimal("3"),
            approvals=(
                Approval.create_pending(
                    approval_id=uuid4(),
                    request_id=uuid4(),
                    step_no=1,
                    approver_user_id=MANAGER_ID,
                    now=NOW,
                ),
            ),
            created_at=NOW,
            updated_at=NOW,
        )


def test_submit_accepts_hours_unit_and_positive_hours() -> None:
    request = submitted(
        unit=AbsenceUnit.HOURS,
        days_count=Decimal("0"),
        hours_count=Decimal("4"),
    )

    assert request.hours_count == Decimal("4")
    assert request.status is RequestStatus.SUBMITTED


def test_apply_outcome_needs_documents_and_rejection_are_recorded() -> None:
    needs_doc = submitted()
    needs_doc.apply_outcome(
        RequestStatus.NEEDS_DOC,
        policy_id=POLICY_ID,
        policy_version=1,
        now=NOW,
    )
    assert needs_doc.status is RequestStatus.NEEDS_DOC
    assert [event.event_type for event in needs_doc.pull_events()] == [
        "request.submitted",
        "request.needs_doc",
    ]

    rejected = submitted()
    rejected.apply_outcome(
        RequestStatus.REJECTED,
        policy_id=POLICY_ID,
        policy_version=1,
        now=NOW,
    )
    assert rejected.status is RequestStatus.REJECTED
    assert rejected.decided_at == NOW


def test_apply_outcome_rejects_unknown_status_and_double_pinning() -> None:
    request = submitted()
    with pytest.raises(InvariantViolation) as raised:
        request.apply_outcome(
            RequestStatus.CANCELLED,
            policy_id=POLICY_ID,
            policy_version=1,
            now=NOW,
        )
    assert raised.value.code == "request.outcome.invalid_status"

    request.apply_outcome(
        RequestStatus.RECORDED,
        policy_id=POLICY_ID,
        policy_version=1,
        now=NOW,
    )
    with pytest.raises(InvalidTransition) as raised:
        request.apply_outcome(
            RequestStatus.RECORDED,
            policy_id=POLICY_ID,
            policy_version=1,
            now=NOW,
        )
    assert raised.value.code == "request.outcome.invalid_source"


def test_approval_delegate_and_veto_transitions() -> None:
    approval = Approval.create_pending(
        approval_id=uuid4(),
        request_id=uuid4(),
        step_no=1,
        approver_user_id=MANAGER_ID,
        now=NOW,
    )
    approval.delegate(now=NOW, delegated_from_user_id=uuid4())
    assert approval.status is ApprovalStatus.DELEGATED

    approved = Approval.create_pending(
        approval_id=uuid4(),
        request_id=uuid4(),
        step_no=1,
        approver_user_id=MANAGER_ID,
        now=NOW,
    )
    approved.approve(now=NOW)
    approved.veto(now=NOW, comment="coverage")
    assert approved.status is ApprovalStatus.VETOED
    approved.veto(now=NOW, comment="again")
    assert approved.status is ApprovalStatus.VETOED

    pending_approval = Approval.create_pending(
        approval_id=uuid4(),
        request_id=uuid4(),
        step_no=1,
        approver_user_id=MANAGER_ID,
        now=NOW,
    )
    with pytest.raises(InvalidTransition):
        pending_approval.veto(now=NOW)
    with pytest.raises(InvariantViolation):
        pending_approval.delegate(now=NOW, delegated_from_user_id=MANAGER_ID)


def test_approved_request_veto_reuses_the_veto_window() -> None:
    request = pending()
    request.approve(now=NOW + timedelta(hours=1), approver_user_id=MANAGER_ID, comment="ok")
    request.veto_until = NOW + timedelta(hours=24)

    request.veto(now=NOW + timedelta(hours=2), actor_user_id=MANAGER_ID, reason="risk")

    assert request.status is RequestStatus.VETOED
    assert request.approvals[0].status is ApprovalStatus.VETOED


def test_veto_without_window_and_on_ineligible_status() -> None:
    request = submitted()
    request.apply_outcome(
        RequestStatus.AUTO_APPROVED,
        policy_id=POLICY_ID,
        policy_version=1,
        veto_until=NOW + timedelta(hours=24),
        now=NOW,
    )
    request.veto_until = None
    with pytest.raises(InvalidTransition) as raised:
        request.veto(now=NOW + timedelta(hours=1), actor_user_id=MANAGER_ID, reason="risk")
    assert raised.value.code == "request.veto.no_window"

    request.cancel(now=NOW, reason="done")
    with pytest.raises(InvalidTransition) as raised:
        request.veto(now=NOW, actor_user_id=MANAGER_ID, reason="risk")
    assert raised.value.code == "request.terminal"


def test_materialization_is_idempotent_and_close_requires_a_materialized_status() -> None:
    request = submitted()
    with pytest.raises(InvalidTransition):
        request.record_materialization(now=NOW)
    with pytest.raises(InvalidTransition):
        request.close(now=NOW)

    recorded = submitted()
    recorded.apply_outcome(RequestStatus.RECORDED, policy_id=POLICY_ID, policy_version=1, now=NOW)
    recorded.record_materialization(now=NOW)
    recorded.record_materialization(now=NOW + timedelta(hours=1))
    assert recorded.materialized_at == NOW
    recorded.close(now=NOW + timedelta(days=1))
    recorded.close(now=NOW + timedelta(days=2))
    assert recorded.status is RequestStatus.CLOSED
    assert recorded.closed_at == NOW + timedelta(days=1)


def test_cancel_from_submitted_and_after_close() -> None:
    request = submitted()
    request.cancel(now=NOW, reason="changed plans")
    assert request.status is RequestStatus.CANCELLED
    with pytest.raises(InvalidTransition):
        request.cancel(now=NOW, reason="again")


def test_decide_on_a_wrong_status_is_rejected() -> None:
    request = submitted()
    with pytest.raises(InvalidTransition) as raised:
        request.approve(now=NOW, approver_user_id=MANAGER_ID)
    assert raised.value.code == "request.approval.status"

    request.cancel(now=NOW, reason="done")
    with pytest.raises(InvalidTransition) as raised:
        request.reject(now=NOW, approver_user_id=MANAGER_ID, comment="no")
    assert raised.value.code == "request.terminal"
