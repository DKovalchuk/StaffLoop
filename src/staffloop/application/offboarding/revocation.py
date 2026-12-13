"""Shared revocation helpers for date-X and immediate separation (AC-05)."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from uuid import UUID

from staffloop.application.offboarding.common import PENDING_REQUEST_STATUSES
from staffloop.application.offboarding.ports import OffboardingUnitOfWork
from staffloop.domain.absences.absence_type import AbsenceUnit
from staffloop.domain.absences.request import Request
from staffloop.domain.identity_access.user import UserStatus


def revoke_access(
    uow: OffboardingUnitOfWork,
    user_id: UUID,
    *,
    now: datetime,
    revoked_by_user_id: UUID,
) -> tuple[int, int]:
    """Disable the account, revoke every session and every active agent token."""
    disabled = 0
    user = uow.users.get(user_id)
    if user is not None and user.status is UserStatus.ACTIVE:
        loaded_version = user.version
        user.disable(reason="offboarding", now=now)
        uow.users.save(user, expected_version=loaded_version)
        disabled = 1
    uow.sessions.revoke_all_for_user(user_id, now)
    revoked = 0
    for token in uow.agent_tokens.list_active_for_user(user_id):
        expected_version = token.version
        token.revoke(now=now, revoked_by_user_id=revoked_by_user_id)
        uow.agent_tokens.save(token, expected_version=expected_version, now=now)
        for event in token.pull_events():
            uow.events.append(event, organization_id=token.organization_id)
        revoked += 1
    return disabled, revoked


def cancel_pending_requests(uow: OffboardingUnitOfWork, employee_id: UUID, *, now: datetime) -> int:
    """Cancel the departing employee's pending leave requests and release reservations."""
    cancelled = 0
    for request in uow.requests.list_for_subject(employee_id, statuses=PENDING_REQUEST_STATUSES):
        if request.request_type.value != "absence":
            continue
        release_reservation(uow, request)
        expected = request.version
        request.cancel(now=now, reason="offboarding")
        uow.requests.save(request, expected_version=expected)
        for event in request.pull_events():
            uow.events.append(event, organization_id=request.organization_id)
        cancelled += 1
    return cancelled


def release_reservation(uow: OffboardingUnitOfWork, request: Request) -> None:
    """Release the reserved days of a pending request, if any."""
    if request.absence_type_id is None or request.starts_on is None or request.days_count is None:
        return
    amount: Decimal = (
        request.hours_count
        if request.unit is AbsenceUnit.HOURS and request.hours_count is not None
        else request.days_count
    )
    if amount <= 0:
        return
    for balance in uow.balances.list_for_employee(request.subject_employee_id):
        if (
            balance.absence_type_id == request.absence_type_id
            and balance.period_year == request.starts_on.year
        ):
            if balance.pending_days >= amount:
                expected = balance.version
                balance.release(amount)
                uow.balances.save(balance, expected_version=expected)
            return
