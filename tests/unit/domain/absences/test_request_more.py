"""Additional request/approval/absence/balance branches for the T06 domain gate."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from uuid import UUID, uuid4

import pytest

from staffloop.domain.absences.absence import Absence
from staffloop.domain.absences.absence_type import AbsenceUnit
from staffloop.domain.absences.balance import LeaveBalance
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
ORG = UUID("01000000-0000-4000-8000-000000000001")
POLICY = UUID("0f000000-0000-4000-8000-000000000001")
TYPE = UUID("0a000000-0000-4000-8000-000000000001")
EMP = UUID("06000000-0000-4000-8000-000000000005")
USER = UUID("05000000-0000-4000-8000-000000000005")
MANAGER = UUID("05000000-0000-4000-8000-000000000004")
UNIT = UUID("02000000-0000-4000-8000-000000000003")


def make_request(**overrides: object) -> Request:
    values: dict[str, object] = {
        "request_id": uuid4(),
        "organization_id": ORG,
        "request_no": "REQ-MORE-1",
        "absence_type_id": TYPE,
        "subject_employee_id": EMP,
        "requested_by_user_id": USER,
        "created_by_user_id": USER,
        "org_unit_id": UNIT,
        "starts_on": date(2026, 8, 10),
        "ends_on": date(2026, 8, 12),
        "unit": AbsenceUnit.CALENDAR_DAYS,
        "days_count": Decimal("3"),
        "now": NOW,
    }
    values.update(overrides)
    return Request.submit_leave(**values)  # type: ignore[arg-type]


def auto_request(**overrides: object) -> Request:
    request = make_request(**overrides)
    request.apply_outcome(
        RequestStatus.AUTO_APPROVED,
        policy_id=POLICY,
        policy_version=1,
        approver_user_id=MANAGER,
        veto_until=NOW + timedelta(hours=24),
        now=NOW,
    )
    return request


def test_approval_constructor_and_terminal_guards() -> None:
    with pytest.raises(InvariantViolation):
        Approval(
            id=uuid4(),
            request_id=uuid4(),
            step_no=0,
            approver_user_id=MANAGER,
            status=ApprovalStatus.PENDING,
            created_at=NOW,
            updated_at=NOW,
        )
    with pytest.raises(InvariantViolation):
        Approval(
            id=uuid4(),
            request_id=uuid4(),
            step_no=1,
            approver_user_id=MANAGER,
            status=ApprovalStatus.PENDING,
            decided_at=NOW,
            created_at=NOW,
            updated_at=NOW,
        )
    approval = Approval.create_pending(
        approval_id=uuid4(),
        request_id=uuid4(),
        step_no=1,
        approver_user_id=MANAGER,
        now=NOW,
    )
    with pytest.raises(InvariantViolation):
        approval.reject(now=NOW, comment="")
    approval.delegate(now=NOW, delegated_from_user_id=uuid4())
    with pytest.raises(InvalidTransition):
        approval.veto(now=NOW)


def test_request_constructor_validation_branches() -> None:
    base: dict[str, object] = {
        "id": uuid4(),
        "organization_id": ORG,
        "request_no": "REQ",
        "request_type": RequestType.ABSENCE,
        "subject_employee_id": EMP,
        "requested_by_user_id": USER,
        "created_by_user_id": USER,
        "org_unit_id": UNIT,
        "status": RequestStatus.SUBMITTED,
        "absence_type_id": TYPE,
        "starts_on": date(2026, 8, 10),
        "ends_on": date(2026, 8, 12),
        "unit": AbsenceUnit.CALENDAR_DAYS,
        "days_count": Decimal("3"),
        "created_at": NOW,
        "updated_at": NOW,
    }
    with pytest.raises(InvariantViolation):
        Request(**{**base, "unit": "wrong"})  # type: ignore[arg-type]
    with pytest.raises(InvariantViolation):
        Request(**{**base, "policy_id": POLICY, "policy_version": 0})  # type: ignore[arg-type]
    with pytest.raises(InvariantViolation):
        Request(**{**base, "created_at": datetime(2026, 1, 1)})  # type: ignore[arg-type]
    bad_approval = Approval.create_pending(
        approval_id=uuid4(),
        request_id=uuid4(),
        step_no=1,
        approver_user_id=MANAGER,
        now=NOW,
    )
    with pytest.raises(InvariantViolation):
        Request(**{**base, "approvals": (bad_approval,)})  # type: ignore[arg-type]
    with pytest.raises(InvariantViolation):
        Request(
            **{
                **base,
                "approvals": (
                    bad_approval,
                    Approval.create_pending(
                        approval_id=uuid4(),
                        request_id=bad_approval.request_id,
                        step_no=1,
                        approver_user_id=MANAGER,
                        now=NOW,
                    ),
                ),
            }
        )  # type: ignore[arg-type]


def test_resignation_request_has_no_absence_fields() -> None:
    request = Request.submit_leave(
        request_id=uuid4(),
        organization_id=ORG,
        request_no="RES-1",
        subject_employee_id=EMP,
        requested_by_user_id=USER,
        created_by_user_id=USER,
        org_unit_id=UNIT,
        starts_on=date(2026, 8, 10),
        ends_on=date(2026, 8, 10),
        unit=AbsenceUnit.CALENDAR_DAYS,
        days_count=Decimal("0"),
        request_type=RequestType.RESIGNATION,
        now=NOW,
    )
    assert request.request_type is RequestType.RESIGNATION
    assert request.status is RequestStatus.SUBMITTED


def test_submit_rejects_naive_instant() -> None:
    with pytest.raises(InvariantViolation):
        make_request(now=datetime(2026, 6, 15, 9, 0))


def test_pending_director_and_fallback_metadata() -> None:
    request = make_request()
    request.apply_outcome(
        RequestStatus.PENDING_DIRECTOR,
        policy_id=POLICY,
        policy_version=1,
        approver_user_id=MANAGER,
        delegated_from_user_id=USER,
        is_fallback=True,
        now=NOW,
    )
    assert request.current_approver_user_id == MANAGER
    assert request.approvals[0].is_fallback is True
    assert request.approvals[0].delegated_from_user_id == USER
    events = [event.event_type for event in request.pull_events()]
    assert events == ["request.submitted", "request.routed", "approval.requested"]


def test_veto_after_local_start_is_refused() -> None:
    request = auto_request(starts_on=date(2026, 6, 1), ends_on=date(2026, 6, 3))
    with pytest.raises(InvalidTransition) as raised:
        request.veto(now=NOW, actor_user_id=MANAGER, reason="late")
    assert raised.value.code == "request.veto.after_start"


def test_veto_approval_event_and_approved_veto_branch() -> None:
    request = make_request()
    request.apply_outcome(
        RequestStatus.PENDING_MANAGER,
        policy_id=POLICY,
        policy_version=1,
        approver_user_id=MANAGER,
        now=NOW,
    )
    request.approve(now=NOW, approver_user_id=MANAGER)
    request.veto_until = NOW + timedelta(hours=24)
    request.pull_events()
    request.veto(now=NOW + timedelta(hours=1), actor_user_id=MANAGER, reason="risk")
    assert [event.event_type for event in request.pull_events()] == [
        "approval.vetoed",
        "request.vetoed",
    ]


def test_cancel_and_close_invalid_sources() -> None:
    request = make_request()
    request.cancel(now=NOW, reason="plans")
    with pytest.raises(InvalidTransition):
        request.close(now=NOW)

    recorded = make_request()
    recorded.apply_outcome(RequestStatus.RECORDED, policy_id=POLICY, policy_version=1, now=NOW)
    recorded.record_materialization(now=NOW)
    with pytest.raises(InvalidTransition):
        recorded.cancel(now=NOW, reason="no")


def test_current_approval_missing_is_a_typed_error() -> None:
    request = make_request()
    request.apply_outcome(
        RequestStatus.PENDING_MANAGER,
        policy_id=POLICY,
        policy_version=1,
        approver_user_id=MANAGER,
        now=NOW,
    )
    request.approvals = ()
    with pytest.raises(InvalidTransition) as raised:
        request.approve(now=NOW, approver_user_id=MANAGER)
    assert raised.value.code == "request.approval.missing"


def test_absence_records_split_and_snapshot_fields() -> None:
    absence = Absence.plan(
        absence_id=uuid4(),
        organization_id=ORG,
        employee_id=EMP,
        absence_type_id=TYPE,
        starts_on=date(2026, 8, 10),
        ends_on=date(2026, 8, 12),
        unit=AbsenceUnit.CALENDAR_DAYS,
        days_count=Decimal("3"),
        pay_split={"employer_days": "3", "cnas_days": "0"},
        coverage_snapshot={"ok": False},
        recorded_by_user_id=USER,
        recorded_at=NOW,
        now=NOW,
    )
    assert absence.pay_split == {"employer_days": "3", "cnas_days": "0"}
    assert absence.coverage_snapshot == {"ok": False}
    assert absence.recorded_by_user_id == USER
    assert absence.recorded_at == NOW


def test_balance_restore_consumed_branches() -> None:
    balance = LeaveBalance.grant(
        balance_id=uuid4(),
        organization_id=ORG,
        employee_id=EMP,
        absence_type_id=TYPE,
        period_year=2026,
        unit=AbsenceUnit.CALENDAR_DAYS,
        entitlement_days=Decimal("28"),
        used_days=Decimal("3"),
    )
    balance.restore_consumed(Decimal("3"))
    assert balance.used_days == 0
    with pytest.raises(InvariantViolation):
        balance.restore_consumed(Decimal("1"))
    with pytest.raises(InvariantViolation):
        balance.restore_consumed(Decimal("0"))


def test_attach_document_resumes_a_needs_doc_request() -> None:
    request = make_request()
    request.apply_outcome(
        RequestStatus.NEEDS_DOC,
        policy_id=POLICY,
        policy_version=1,
        now=NOW,
    )
    request.pull_events()
    request.attach_document(now=NOW)
    assert request.status is RequestStatus.SUBMITTED
    assert [event.event_type for event in request.pull_events()] == ["request.submitted"]


def test_escalation_and_delegation_create_the_next_step() -> None:
    request = make_request()
    request.apply_outcome(
        RequestStatus.PENDING_MANAGER,
        policy_id=POLICY,
        policy_version=1,
        approver_user_id=MANAGER,
        now=NOW,
    )
    request.escalate(
        now=NOW,
        approver_user_id=uuid4(),
        approval_id=uuid4(),
        delegated_from_user_id=MANAGER,
    )
    assert request.status is RequestStatus.PENDING_DIRECTOR
    assert len(request.approvals) == 2
    assert request.approvals[0].status is ApprovalStatus.DELEGATED
    assert request.approvals[1].step_no == 2

    delegated = make_request()
    delegated.apply_outcome(
        RequestStatus.PENDING_MANAGER,
        policy_id=POLICY,
        policy_version=1,
        approver_user_id=MANAGER,
        now=NOW,
    )
    delegate = uuid4()
    delegated.delegate_approval(
        now=NOW,
        approver_user_id=delegate,
        approval_id=uuid4(),
        delegated_from_user_id=MANAGER,
    )
    assert delegated.status is RequestStatus.PENDING_MANAGER
    assert delegated.current_approver_user_id == delegate
    assert delegated.approvals[-1].approver_user_id == delegate
