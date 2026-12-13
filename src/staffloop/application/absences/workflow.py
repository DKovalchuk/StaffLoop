"""Request, sick-record and decision use cases (T06).

One public ``execute`` per class, one transaction per command. The aggregate records domain
events; this layer persists the aggregate, the trace, the absence, the balance, the audit
entry and the outbox rows together. The idempotency claim is taken after authorization and
completed with the response body, so a replay never repeats a side effect.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import replace
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any
from uuid import NAMESPACE_URL, UUID, uuid4, uuid5

import structlog

from staffloop.application.absences.facts import LeaveFactsAssembler, LeaveRequestInput
from staffloop.application.absences.ports import (
    MutationResult,
    PolicyCatalogue,
    RequestUnitOfWork,
    RequestUnitOfWorkFactory,
)
from staffloop.application.ports.identity import (
    AccessProfile,
    ApplicationError,
    AuthenticationFailed,
)
from staffloop.core.clock import Clock
from staffloop.domain.absences.absence import Absence
from staffloop.domain.absences.absence_type import AbsenceCode, AbsenceType, AbsenceUnit
from staffloop.domain.absences.request import Request, RequestStatus
from staffloop.domain.documents_notifications.notification import (
    Notification,
    NotificationChannel,
)
from staffloop.domain.documents_notifications.payroll import (
    SICK_CNAS_CODE,
    SICK_EMPLOYER_CODE,
    PayrollExportRow,
)
from staffloop.domain.identity_access.access import (
    AuthorizationDenied,
    assert_employee_access,
    assert_permission,
    assert_separation_of_duties,
)
from staffloop.domain.platform.audit import AuditRecord
from staffloop.domain.platform.outbox import OutboxEvent
from staffloop.domain.policy.engine import EvaluationRequest, evaluate_policy, guard_rejection
from staffloop.domain.policy.sick_split import SickSplit
from staffloop.domain.policy.trace import AlternativesAttachment, DecisionTrace
from staffloop.domain.shared.events import DomainEvent

IDEMPOTENCY_TTL = timedelta(hours=24)
DEFAULT_LOCALE = "ru"


def _request_no(now: datetime) -> str:
    return f"REQ-{now.year}-{uuid4().hex[:6].upper()}"


def _as_uuid(value: str | None) -> UUID | None:
    if not value:
        return None
    try:
        return UUID(value)
    except ValueError:
        return None


def _number(value: Decimal | None) -> float | None:
    return float(value) if value is not None else None


class _WorkflowUseCase:
    """Shared authorization, audit, outbox and notification helpers."""

    def __init__(
        self,
        uow_factory: RequestUnitOfWorkFactory,
        *,
        clock: Clock,
        policies: PolicyCatalogue,
    ) -> None:
        self._uow_factory = uow_factory
        self._clock = clock
        self._policies = policies

    def _actor(
        self,
        uow: RequestUnitOfWork,
        user_id: UUID,
        now: datetime,
        permission: str,
        *,
        request_id: str | None = None,
        correlation_id: UUID | None = None,
    ) -> AccessProfile:
        profile = uow.directory.load_profile(user_id, now=now)
        if profile is None:
            raise AuthenticationFailed("authentication_required")
        if not profile.is_active:
            raise AuthenticationFailed("user_disabled", status=403)
        try:
            assert_permission(profile.grant(), permission)
        except AuthorizationDenied as denied:
            uow.audit.append(
                AuditRecord(
                    organization_id=profile.organization_id,
                    action="request.authorize",
                    entity_type="permission",
                    actor_type="user",
                    actor_user_id=profile.user_id,
                    actor_role=profile.primary_role_code,
                    occurred_at=now,
                    outcome="denied",
                    error_code=denied.code,
                    request_id=request_id,
                    correlation_id=correlation_id,
                    after_state={"permission": permission},
                )
            )
            uow.commit()
            raise
        return profile

    def _audit(
        self,
        uow: RequestUnitOfWork,
        *,
        actor: AccessProfile,
        now: datetime,
        action: str,
        entity_type: str,
        entity_id: UUID | None,
        after_state: Mapping[str, object],
        before_state: Mapping[str, object] | None = None,
        request_id: str | None = None,
        correlation_id: UUID | None = None,
        outcome: str = "success",
        error_code: str | None = None,
    ) -> None:
        uow.audit.append(
            AuditRecord(
                organization_id=actor.organization_id,
                action=action,
                entity_type=entity_type,
                actor_type="user",
                actor_user_id=actor.user_id,
                actor_role=actor.primary_role_code,
                occurred_at=now,
                entity_id=entity_id,
                before_state=before_state,
                after_state=after_state,
                request_id=request_id,
                correlation_id=correlation_id,
                outcome=outcome,  # type: ignore[arg-type]
                error_code=error_code,
            )
        )

    def _emit(
        self,
        uow: RequestUnitOfWork,
        aggregate: Any,
        *,
        organization_id: UUID,
        now: datetime,
        correlation_id: UUID | None,
        causation_id: UUID | None = None,
    ) -> None:
        for event in aggregate.pull_events():
            self._append_event(
                uow,
                event,
                organization_id=organization_id,
                correlation_id=correlation_id,
                causation_id=causation_id,
            )

    def _append_event(
        self,
        uow: RequestUnitOfWork,
        event: DomainEvent,
        *,
        organization_id: UUID,
        correlation_id: UUID | None,
        causation_id: UUID | None = None,
    ) -> None:
        event = replace(
            event,
            correlation_id=event.correlation_id or correlation_id,
            causation_id=event.causation_id or causation_id,
        )
        uow.events.append(event, organization_id=organization_id)
        uow.outbox.add(
            OutboxEvent.create_pending(
                outbox_id=uuid4(),
                organization_id=organization_id,
                event_id=event.event_id,
                aggregate_type=event.aggregate_type,
                aggregate_id=event.aggregate_id,
                event_type=event.event_type,
                payload=event.payload,
                headers={
                    "correlation_id": (str(event.correlation_id) if event.correlation_id else ""),
                    "causation_id": str(event.causation_id) if event.causation_id else "",
                },
                available_at=event.occurred_at,
                now=event.occurred_at,
            )
        )

    def _emit_trace(
        self,
        uow: RequestUnitOfWork,
        trace: DecisionTrace,
        *,
        organization_id: UUID,
        correlation_id: UUID | None,
    ) -> None:
        self._append_event(
            uow,
            DomainEvent(
                event_id=uuid4(),
                event_type="decision.recorded",
                event_version=1,
                occurred_at=trace.evaluated_at,
                aggregate_type="decision_trace",
                aggregate_id=trace.trace_id,
                aggregate_version=1,
                actor_type="system",
                payload={
                    "trace_id": str(trace.trace_id),
                    "request_id": str(trace.request_id),
                    "policy_version": trace.policy_version,
                    "outcome": trace.outcome.value,
                },
            ),
            organization_id=organization_id,
            correlation_id=correlation_id,
        )

    def _notify(
        self,
        uow: RequestUnitOfWork,
        *,
        organization_id: UUID,
        recipient_user_id: UUID | None,
        channel: NotificationChannel,
        template_key: str,
        payload: Mapping[str, object],
        related_entity_type: str,
        related_entity_id: UUID,
        now: datetime,
        locale: str = DEFAULT_LOCALE,
        correlation_id: UUID | None = None,
    ) -> None:
        if recipient_user_id is None:
            return
        notification = Notification.queue(
            notification_id=uuid4(),
            organization_id=organization_id,
            recipient_user_id=recipient_user_id,
            channel=channel,
            template_key=template_key,
            locale=locale,
            payload=dict(payload),
            related_entity_type=related_entity_type,
            related_entity_id=related_entity_id,
            now=now,
        )
        uow.notifications.add(notification)
        uow.outbox.add(
            OutboxEvent.create_pending(
                outbox_id=uuid4(),
                organization_id=organization_id,
                aggregate_type="notification",
                aggregate_id=notification.id,
                event_type="notification.queued",
                payload={"notification_id": str(notification.id)},
                headers={
                    "correlation_id": (str(correlation_id) if correlation_id is not None else ""),
                    "causation_id": "",
                },
                available_at=now,
                now=now,
            )
        )

    def _claim(
        self,
        uow: RequestUnitOfWork,
        *,
        profile: AccessProfile,
        idempotency_key: str,
        request_hash: str,
        method: str,
        path: str,
        now: datetime,
    ) -> MutationResult | None:
        replay = uow.idempotency.begin(
            organization_id=profile.organization_id,
            principal_id=profile.user_id,
            method=method,
            path=path,
            key=idempotency_key,
            request_hash=request_hash,
            now=now,
            ttl=IDEMPOTENCY_TTL,
        )
        if replay is None:
            return None
        return MutationResult(
            body=dict(replay.response_body or {}),
            status_code=replay.response_status or 200,
            replayed=True,
            headers={"Idempotency-Replayed": "true"},
        )

    def _complete(
        self,
        uow: RequestUnitOfWork,
        *,
        profile: AccessProfile,
        idempotency_key: str,
        body: Mapping[str, object],
        status_code: int,
        now: datetime,
    ) -> MutationResult:
        uow.idempotency.complete(
            principal_id=profile.user_id,
            key=idempotency_key,
            response_status=status_code,
            response_body=dict(body),
            now=now,
        )
        return MutationResult(body=dict(body), status_code=status_code)

    @staticmethod
    def _approval_body(request: Request, actor_id: UUID) -> dict[str, object]:
        approval = request.approvals[-1] if request.approvals else None
        if approval is None:
            return {
                "id": str(request.id),
                "request_id": str(request.id),
                "approver_user_id": str(actor_id),
                "step_no": 1,
                "is_fallback": False,
                "delegated_from_user_id": None,
                "status": "vetoed" if request.status is RequestStatus.VETOED else "approved",
                "decided_at": (
                    request.decided_at.isoformat() if request.decided_at is not None else None
                ),
                "comment": request.decision_note,
                "version": request.version,
            }
        return {
            "id": str(approval.id),
            "request_id": str(approval.request_id),
            "approver_user_id": str(approval.approver_user_id),
            "step_no": approval.step_no,
            "is_fallback": approval.is_fallback,
            "delegated_from_user_id": (
                str(approval.delegated_from_user_id) if approval.delegated_from_user_id else None
            ),
            "status": approval.status.value,
            "decided_at": (
                approval.decided_at.isoformat() if approval.decided_at is not None else None
            ),
            "comment": approval.comment,
            "version": approval.version,
        }

    @staticmethod
    def _absence_body(absence: Absence, absence_type_code: str) -> dict[str, object]:
        return {
            "id": str(absence.id),
            "employee_id": str(absence.employee_id),
            "absence_type": absence_type_code,
            "date_range": {
                "start_date": absence.starts_on.isoformat(),
                "end_date": absence.ends_on.isoformat(),
            },
            "unit": absence.unit.value,
            "days_count": float(absence.days_count),
            "working_days_count": float(absence.working_days_count),
            "hours_count": float(absence.hours_count),
            "status": absence.status.value,
            "request_id": str(absence.request_id) if absence.request_id else None,
            "document_id": str(absence.document_id) if absence.document_id else None,
            "coverage_alert": absence.coverage_alert,
            "version": absence.version,
        }

    def _request_body(self, uow: RequestUnitOfWork, request: Request) -> dict[str, object]:
        latest = uow.traces.latest_for_request(request.id)
        trace_id = latest.get("trace_id") if latest else None
        policy_code = latest.get("policy_id") if latest else None
        absence = (
            uow.absences.get_by_request(request.id)
            if hasattr(uow.absences, "get_by_request")
            else None
        )
        absence_type = (
            uow.request_read.absence_type(request.organization_id, request.absence_type_id)
            if request.absence_type_id is not None
            else None
        )
        date_range = (
            {"start_date": request.starts_on.isoformat(), "end_date": request.ends_on.isoformat()}
            if request.starts_on is not None and request.ends_on is not None
            else None
        )
        return {
            "id": str(request.id),
            "request_no": request.request_no,
            "request_type": request.request_type.value,
            "absence_type": absence_type.code.value if absence_type is not None else None,
            "requested_by_user_id": str(request.requested_by_user_id),
            "subject_employee_id": str(request.subject_employee_id),
            "org_unit_id": str(request.org_unit_id),
            "date_range": date_range,
            "unit": request.unit.value if request.unit is not None else None,
            "days_count": _number(request.days_count),
            "hours_count": _number(request.hours_count),
            "status": request.status.value,
            "current_approver_user_id": (
                str(request.current_approver_user_id)
                if request.current_approver_user_id is not None
                else None
            ),
            "policy_id": policy_code
            or (str(request.policy_id) if request.policy_id is not None else None),
            "policy_version": request.policy_version,
            "decision_trace_id": str(trace_id) if trace_id is not None else None,
            "absence_id": str(absence.id) if absence is not None else None,
            "version": request.version,
            "created_at": request.created_at.isoformat(),
            "updated_at": request.updated_at.isoformat(),
        }

    def _materialize(
        self,
        uow: RequestUnitOfWork,
        request: Request,
        *,
        absence_type: AbsenceType,
        now: datetime,
        working_days: int,
        coverage_alert: bool,
        document_id: UUID | None = None,
        pay_split: dict[str, object] | None = None,
        coverage_snapshot: dict[str, object] | None = None,
        recorded_by_user_id: UUID | None = None,
        recorded_at: datetime | None = None,
    ) -> Absence:
        existing = (
            uow.absences.get_by_request(request.id)
            if hasattr(uow.absences, "get_by_request")
            else None
        )
        if existing is not None:
            return existing
        assert request.starts_on is not None and request.ends_on is not None
        absence = Absence.plan(
            absence_id=uuid4(),
            organization_id=request.organization_id,
            employee_id=request.subject_employee_id,
            absence_type_id=request.absence_type_id,  # type: ignore[arg-type]
            starts_on=request.starts_on,
            ends_on=request.ends_on,
            unit=request.unit or AbsenceUnit.CALENDAR_DAYS,
            days_count=request.days_count or Decimal("0"),
            working_days_count=Decimal(working_days),
            hours_count=request.hours_count or Decimal("0"),
            request_id=request.id,
            document_id=document_id,
            coverage_alert=coverage_alert,
            pay_split=pay_split,
            coverage_snapshot=coverage_snapshot,
            recorded_by_user_id=recorded_by_user_id,
            recorded_at=recorded_at,
            now=now,
        )
        uow.absences.add(absence)
        request.record_materialization(now=now)
        return absence

    def _reserve(
        self,
        uow: RequestUnitOfWork,
        request: Request,
        *,
        absence_type: AbsenceType,
        now: datetime,
    ) -> None:
        if absence_type.code is AbsenceCode.SICK:
            return
        if absence_type.code not in {AbsenceCode.ANNUAL, AbsenceCode.TIME_OFF}:
            return
        if request.days_count is None and request.hours_count is None:
            return
        amount = (
            request.hours_count
            if (request.unit or absence_type.unit) is AbsenceUnit.HOURS
            else request.days_count
        )
        if not amount or amount <= 0:
            return
        assert request.absence_type_id is not None
        balance = uow.request_read.balance(
            request.subject_employee_id,
            request.absence_type_id,
            request.starts_on.year,  # type: ignore[union-attr]
        )
        if balance is None:
            raise ApplicationError("balance_not_found", status=409)
        if balance.pending_days >= amount:
            return
        expected = balance.version
        balance.reserve(amount)
        uow.balances.save(balance, expected_version=expected)

    def _consume(self, uow: RequestUnitOfWork, request: Request) -> None:
        if request.absence_type_id is None or request.starts_on is None:
            return
        absence_type = uow.request_read.absence_type(
            request.organization_id, request.absence_type_id
        )
        if absence_type is None or absence_type.code not in {
            AbsenceCode.ANNUAL,
            AbsenceCode.TIME_OFF,
        }:
            return
        amount = request.hours_count if request.unit is AbsenceUnit.HOURS else request.days_count
        if not amount or amount <= 0:
            return
        balance = uow.request_read.balance(
            request.subject_employee_id,
            request.absence_type_id,
            request.starts_on.year,
        )
        if balance is None:
            return
        if balance.pending_days >= amount:
            expected = balance.version
            balance.consume(amount)
            uow.balances.save(balance, expected_version=expected)

    def _reverse_balance(self, uow: RequestUnitOfWork, request: Request) -> None:
        """Restore a consumption for a veto; fall back to releasing a pending reservation."""
        if request.absence_type_id is None or request.starts_on is None:
            return
        absence_type = uow.request_read.absence_type(
            request.organization_id, request.absence_type_id
        )
        if absence_type is None or absence_type.code not in {
            AbsenceCode.ANNUAL,
            AbsenceCode.TIME_OFF,
        }:
            return
        amount = request.hours_count if request.unit is AbsenceUnit.HOURS else request.days_count
        if not amount or amount <= 0:
            return
        balance = uow.request_read.balance(
            request.subject_employee_id,
            request.absence_type_id,
            request.starts_on.year,
        )
        if balance is None:
            return
        expected = balance.version
        if balance.used_days >= amount and request.materialized_at is not None:
            balance.restore_consumed(amount)
            uow.balances.save(balance, expected_version=expected)
        elif balance.pending_days >= amount:
            balance.release(amount)
            uow.balances.save(balance, expected_version=expected)

    def _release(self, uow: RequestUnitOfWork, request: Request) -> None:
        if request.absence_type_id is None or request.starts_on is None:
            return
        absence_type = uow.request_read.absence_type(
            request.organization_id, request.absence_type_id
        )
        if absence_type is None or absence_type.code not in {
            AbsenceCode.ANNUAL,
            AbsenceCode.TIME_OFF,
        }:
            return
        amount = request.hours_count if request.unit is AbsenceUnit.HOURS else request.days_count
        if not amount or amount <= 0:
            return
        balance = uow.request_read.balance(
            request.subject_employee_id,
            request.absence_type_id,
            request.starts_on.year,
        )
        if balance is None or balance.pending_days < amount:
            return
        expected = balance.version
        balance.release(amount)
        uow.balances.save(balance, expected_version=expected)

    def _trace(
        self,
        assembled: Any,
        *,
        request_id: UUID,
        profile: AccessProfile,
        correlation_id: UUID,
        now: datetime,
    ) -> DecisionTrace:
        if assembled.approval_chain is None:
            assert assembled.approval_error is not None
            return guard_rejection(
                assembled.policy,
                trace_id=uuid4(),
                request_id=request_id,
                actor_id=str(profile.employee_id),
                correlation_id=str(correlation_id),
                evaluated_at=now,
                starts_on=assembled.snapshot.value("request.starts_on"),
                facts=assembled.snapshot,
                requester_employee_id=str(profile.employee_id),
                code=assembled.approval_error.code,
                message=str(assembled.approval_error),
            )
        trace = evaluate_policy(
            assembled.policy,
            EvaluationRequest(
                trace_id=uuid4(),
                request_id=request_id,
                actor_id=str(profile.employee_id),
                correlation_id=str(correlation_id),
                evaluated_at=now,
                starts_on=assembled.snapshot.value(
                    "request.starts_on",
                ),
                facts=assembled.snapshot,
                approval=assembled.approval_chain,
                requester_employee_id=str(profile.employee_id),
                alternatives=assembled.alternatives,
            ),
        )
        if trace.alternatives.items:
            trace = replace(
                trace,
                alternatives=AlternativesAttachment(
                    items=tuple(
                        {**dict(item), "reason_code": trace.reason_code}
                        for item in trace.alternatives.items
                    ),
                    complete=trace.alternatives.complete,
                    reason_code=trace.reason_code,
                ),
            )
        return trace

    @staticmethod
    def _approver_user(assembled: Any, selector_employee_id: str | None) -> UUID | None:
        if selector_employee_id is None:
            return None
        return assembled.data.approval.employee_user_ids.get(selector_employee_id)

    @staticmethod
    def _correlation(value: UUID | str | None) -> UUID:
        if isinstance(value, UUID):
            return value
        return _as_uuid(value) or uuid4()

    @staticmethod
    def _manager_user_for(assembled: Any) -> UUID | None:
        manager_id = assembled.data.approval.requester.manager_id
        if manager_id is None:
            return None
        return assembled.data.approval.employee_user_ids.get(manager_id)


class SubmitLeaveRequest(_WorkflowUseCase):
    """Create, evaluate and persist one leave request."""

    def execute(
        self,
        *,
        actor_user_id: UUID,
        absence_type_code: str,
        starts_on: date,
        ends_on: date,
        unit: str | None,
        reason: str | None,
        supporting_document_ids: tuple[UUID, ...],
        idempotency_key: str,
        request_hash: str,
        method: str,
        path: str,
        request_id_header: str | None = None,
        request_id: str | None = None,
        correlation_id: UUID | None = None,
    ) -> MutationResult:
        now = self._clock.now()
        correlation = self._correlation(correlation_id or request_id_header)
        with self._uow_factory() as uow:
            profile = self._actor(
                uow,
                actor_user_id,
                now,
                "leave.request.create",
                request_id=request_id,
                correlation_id=correlation,
            )
            if profile.employee_id is None:
                raise AuthorizationDenied("not_found", status=404)
            replay = self._claim(
                uow,
                profile=profile,
                idempotency_key=idempotency_key,
                request_hash=request_hash,
                method=method,
                path=path,
                now=now,
            )
            if replay is not None:
                return replay
            absence_type = uow.absence_types.get_by_code(profile.organization_id, absence_type_code)
            if absence_type is None or not absence_type.is_active:
                raise ApplicationError("unknown_absence_type", status=422)
            if absence_type.code is AbsenceCode.SICK:
                raise ApplicationError("sick_uses_sick_endpoint", status=422)
            chosen_unit = AbsenceUnit(unit) if unit else absence_type.unit
            new_request_id = uuid4()
            absence_type_id = uow.request_read.absence_type_id(
                profile.organization_id, absence_type.code.value
            )
            if absence_type_id is None:
                raise ApplicationError("unknown_absence_type", status=422)
            assembled = LeaveFactsAssembler(uow.request_read).assemble(
                LeaveRequestInput(
                    request_id=new_request_id,
                    employee_id=profile.employee_id,
                    requester_user_id=profile.user_id,
                    absence_type_id=absence_type_id,
                    absence_type=absence_type,
                    starts_on=starts_on,
                    ends_on=ends_on,
                    unit=chosen_unit,
                    submitted_at=now,
                    certificate_present=bool(supporting_document_ids),
                    document_ids=supporting_document_ids,
                ),
                policy_documents=self._policies.documents(),
            )
            trace = self._trace(
                assembled,
                request_id=new_request_id,
                profile=profile,
                correlation_id=correlation,
                now=now,
            )
            days, hours = _charge_fields(chosen_unit, assembled.duration.charged_amount)
            request = Request.submit_leave(
                request_id=new_request_id,
                organization_id=profile.organization_id,
                request_no=_request_no(now),
                absence_type_id=absence_type_id,
                subject_employee_id=profile.employee_id,
                requested_by_user_id=profile.user_id,
                created_by_user_id=profile.user_id,
                org_unit_id=assembled.data.employee.org_unit_id,
                starts_on=starts_on,
                ends_on=ends_on,
                unit=chosen_unit,
                days_count=days,
                hours_count=hours,
                reason=reason,
                now=now,
            )
            policy_row_id = uow.request_read.policy_row_id(trace.policy_id, trace.policy_version)
            if policy_row_id is None:
                raise ApplicationError("policy_not_persisted", status=500)
            approver_employee_id = trace.approver_selector.current_approver_id
            approver_user_id = self._approver_user(assembled, approver_employee_id)
            if (
                trace.request_status.value in {"pending_manager", "pending_director"}
                and approver_user_id is None
            ):
                raise ApplicationError("approver_unavailable", status=409)
            request.apply_outcome(
                RequestStatus(trace.request_status.value),
                policy_id=policy_row_id,
                policy_version=trace.policy_version,
                approver_user_id=approver_user_id,
                approval_id=uuid4(),
                delegated_from_user_id=(
                    assembled.data.approval.employee_user_ids.get(trace.approver_selector.chain[0])
                    if trace.approver_selector.delegation.active and trace.approver_selector.chain
                    else None
                ),
                is_fallback=trace.approver_selector.resolved_by == "fallback",
                veto_until=(trace.veto.veto_until if trace.veto.veto_until is not None else None),
                now=now,
            )
            uow.requests.add(request)
            uow.traces.add(
                trace,
                organization_id=profile.organization_id,
                policy_row_id=policy_row_id,
                actor_user_id=profile.user_id,
                correlation_id=correlation,
            )
            self._emit_trace(
                uow,
                trace,
                organization_id=profile.organization_id,
                correlation_id=correlation,
            )
            materialize_version = request.version
            absence = None
            if trace.request_status.value in {"auto_approved", "recorded"}:
                absence = self._materialize(
                    uow,
                    request,
                    absence_type=absence_type,
                    now=now,
                    working_days=assembled.duration.working_days,
                    coverage_alert=absence_type.coverage_alert,
                )
            if trace.request_status.value not in {"rejected", "recorded"}:
                self._reserve(uow, request, absence_type=absence_type, now=now)
            if trace.request_status.value == "auto_approved":
                self._consume(uow, request)
            if request.version != materialize_version:
                uow.requests.save(request, expected_version=materialize_version)
            self._emit(
                uow,
                request,
                organization_id=profile.organization_id,
                now=now,
                correlation_id=correlation,
            )
            if absence is not None:
                self._emit(
                    uow,
                    absence,
                    organization_id=profile.organization_id,
                    now=now,
                    correlation_id=correlation,
                )
            self._notify_leave(
                uow,
                profile=profile,
                request=request,
                trace=trace,
                approver_user_id=approver_user_id,
                employee_user_ids=assembled.data.approval.employee_user_ids,
                now=now,
                correlation_id=correlation,
            )
            self._audit(
                uow,
                actor=profile,
                now=now,
                action="request.submit",
                entity_type="request",
                entity_id=request.id,
                after_state={
                    "status": request.status.value,
                    "policy_version": trace.policy_version,
                    "trace_id": str(trace.trace_id),
                    "absence_type": absence_type.code.value,
                },
                request_id=request_id,
                correlation_id=correlation,
            )
            body = {
                "request": self._request_body(uow, request),
                "evaluation": {
                    "outcome": trace.outcome.value,
                    "route": trace.request_status.value,
                    "policy_id": trace.policy_id,
                    "policy_version": trace.policy_version,
                    "trace_id": str(trace.trace_id),
                    "alternatives": trace.alternatives.to_payload()["items"],
                    "warnings": [],
                    "required_documents": sorted(
                        str(item)
                        for item in _iterable(assembled.snapshot.value("document.missing_types"))
                    ),
                },
            }
            result = self._complete(
                uow,
                profile=profile,
                idempotency_key=idempotency_key,
                body=body,
                status_code=201,
                now=now,
            )
            result = MutationResult(
                body=result.body,
                status_code=result.status_code,
                replayed=result.replayed,
                headers={
                    **dict(result.headers),
                    "Location": f"/api/v1/requests/{request.id}/trace",
                },
            )
            uow.commit()
            structlog.get_logger(__name__).info(
                "request.submitted",
                request_id=str(request.id),
                status=request.status.value,
                policy_version=trace.policy_version,
                trace_id=str(trace.trace_id),
            )
            return result

    def preview(
        self,
        *,
        actor_user_id: UUID,
        absence_type_code: str,
        starts_on: date,
        ends_on: date,
        unit: str | None,
        supporting_document_ids: tuple[UUID, ...],
        request_id: str | None = None,
        request_id_header: str | None = None,
        correlation_id: UUID | None = None,
    ) -> dict[str, object]:
        """Evaluate the request without writing anything (agent dry_run)."""
        now = self._clock.now()
        correlation = self._correlation(correlation_id or request_id_header)
        with self._uow_factory() as uow:
            profile = self._actor(
                uow,
                actor_user_id,
                now,
                "leave.request.create",
                request_id=request_id,
                correlation_id=correlation,
            )
            if profile.employee_id is None:
                raise AuthorizationDenied("not_found", status=404)
            absence_type = uow.absence_types.get_by_code(profile.organization_id, absence_type_code)
            if absence_type is None or not absence_type.is_active:
                raise ApplicationError("unknown_absence_type", status=422)
            if absence_type.code is AbsenceCode.SICK:
                raise ApplicationError("sick_uses_sick_endpoint", status=422)
            chosen_unit = AbsenceUnit(unit) if unit else absence_type.unit
            absence_type_id = uow.request_read.absence_type_id(
                profile.organization_id, absence_type.code.value
            )
            if absence_type_id is None:
                raise ApplicationError("unknown_absence_type", status=422)
            assembled = LeaveFactsAssembler(uow.request_read).assemble(
                LeaveRequestInput(
                    request_id=uuid4(),
                    employee_id=profile.employee_id,
                    requester_user_id=profile.user_id,
                    absence_type_id=absence_type_id,
                    absence_type=absence_type,
                    starts_on=starts_on,
                    ends_on=ends_on,
                    unit=chosen_unit,
                    submitted_at=_preview_submitted_at(now),
                    certificate_present=bool(supporting_document_ids),
                    document_ids=supporting_document_ids,
                ),
                policy_documents=self._policies.documents(),
            )
            trace = self._trace(
                assembled,
                request_id=uuid4(),
                profile=profile,
                correlation_id=correlation,
                now=now,
            )
            payload = leave_preview_payload(assembled, trace)
            payload["trace"] = trace.to_payload()
            payload["facts_hash"] = trace.facts.facts_hash
            payload["policy_version"] = trace.policy_version
            return payload

    def _notify_leave(
        self,
        uow: RequestUnitOfWork,
        *,
        profile: AccessProfile,
        request: Request,
        trace: DecisionTrace,
        approver_user_id: UUID | None,
        employee_user_ids: Mapping[str, UUID],
        now: datetime,
        correlation_id: UUID | None = None,
    ) -> None:
        locale = uow.request_read.user_locale(profile.user_id)
        manager_user = approver_user_id
        if manager_user is None and trace.approver_selector.current_approver_id:
            manager_user = employee_user_ids.get(trace.approver_selector.current_approver_id)
        if request.status is RequestStatus.AUTO_APPROVED:
            template = "notification.leave.auto_approved"
            payload = {
                "request_id": str(request.id),
                "veto_until": request.veto_until.isoformat() if request.veto_until else None,
            }
        elif request.status is RequestStatus.NEEDS_DOC:
            template = "notification.leave.documents_required"
            payload = {"request_id": str(request.id)}
        elif request.status in {RequestStatus.PENDING_MANAGER, RequestStatus.PENDING_DIRECTOR}:
            template = "notification.leave.routed"
            payload = {"request_id": str(request.id), "status": request.status.value}
        elif request.status is RequestStatus.REJECTED:
            template = "notification.leave.rejected"
            payload = {"request_id": str(request.id), "reason_code": trace.reason_code}
        else:
            return
        self._notify(
            uow,
            organization_id=profile.organization_id,
            recipient_user_id=manager_user,
            channel=NotificationChannel.IN_APP,
            template_key=template,
            payload=payload,
            related_entity_type="request",
            related_entity_id=request.id,
            now=now,
            locale=locale,
            correlation_id=correlation_id,
        )
        self._notify(
            uow,
            organization_id=profile.organization_id,
            recipient_user_id=manager_user,
            channel=NotificationChannel.EMAIL,
            template_key=template,
            payload=payload,
            related_entity_type="request",
            related_entity_id=request.id,
            now=now,
            locale=locale,
            correlation_id=correlation_id,
        )
        self._notify(
            uow,
            organization_id=profile.organization_id,
            recipient_user_id=profile.user_id,
            channel=NotificationChannel.IN_APP,
            template_key="notification.request.received",
            payload={"request_id": str(request.id), "status": request.status.value},
            related_entity_type="request",
            related_entity_id=request.id,
            now=now,
            locale=locale,
            correlation_id=correlation_id,
        )


class RecordSickLeave(_WorkflowUseCase):
    """Record a sick episode without approval, split pay and write payroll rows."""

    def execute(
        self,
        *,
        actor_user_id: UUID,
        starts_on: date,
        ends_on: date,
        certificate_number: str,
        certificate_issued_on: date,
        certificate_document_id: UUID | None = None,
        note: str | None,
        idempotency_key: str,
        request_hash: str,
        method: str,
        path: str,
        request_id_header: str | None = None,
        request_id: str | None = None,
        correlation_id: UUID | None = None,
    ) -> MutationResult:
        now = self._clock.now()
        correlation = self._correlation(correlation_id or request_id_header)
        with self._uow_factory() as uow:
            profile = self._actor(
                uow,
                actor_user_id,
                now,
                "leave.request.create",
                request_id=request_id,
                correlation_id=correlation,
            )
            if profile.employee_id is None:
                raise AuthorizationDenied("not_found", status=404)
            replay = self._claim(
                uow,
                profile=profile,
                idempotency_key=idempotency_key,
                request_hash=request_hash,
                method=method,
                path=path,
                now=now,
            )
            if replay is not None:
                return replay
            if not certificate_number.strip():
                raise ApplicationError("medical_certificate_required", status=422)
            absence_type = uow.absence_types.get_by_code(profile.organization_id, "sick")
            if absence_type is None:
                raise ApplicationError("unknown_absence_type", status=422)
            new_request_id = uuid4()
            absence_type_id = uow.request_read.absence_type_id(
                profile.organization_id, absence_type.code.value
            )
            if absence_type_id is None:
                raise ApplicationError("unknown_absence_type", status=422)
            assembled = LeaveFactsAssembler(uow.request_read).assemble(
                LeaveRequestInput(
                    request_id=new_request_id,
                    employee_id=profile.employee_id,
                    requester_user_id=profile.user_id,
                    absence_type_id=absence_type_id,
                    absence_type=absence_type,
                    starts_on=starts_on,
                    ends_on=ends_on,
                    unit=AbsenceUnit.CALENDAR_DAYS,
                    submitted_at=now,
                    certificate_present=True,
                    document_ids=(),
                ),
                policy_documents=self._policies.documents(),
            )
            trace = self._trace(
                assembled,
                request_id=new_request_id,
                profile=profile,
                correlation_id=correlation,
                now=now,
            )
            if trace.request_status.value != RequestStatus.RECORDED.value:
                raise ApplicationError("sick_record_rejected", status=409)
            request = Request.submit_leave(
                request_id=new_request_id,
                organization_id=profile.organization_id,
                request_no=_request_no(now),
                absence_type_id=absence_type_id,
                subject_employee_id=profile.employee_id,
                requested_by_user_id=profile.user_id,
                created_by_user_id=profile.user_id,
                org_unit_id=assembled.data.employee.org_unit_id,
                starts_on=starts_on,
                ends_on=ends_on,
                unit=AbsenceUnit.CALENDAR_DAYS,
                days_count=Decimal((ends_on - starts_on).days + 1),
                hours_count=Decimal("0"),
                reason=note,
                now=now,
            )
            policy_row_id = uow.request_read.policy_row_id(trace.policy_id, trace.policy_version)
            if policy_row_id is None:
                raise ApplicationError("policy_not_persisted", status=500)
            request.apply_outcome(
                RequestStatus.RECORDED,
                policy_id=policy_row_id,
                policy_version=trace.policy_version,
                now=now,
            )
            uow.requests.add(request)
            uow.traces.add(
                trace,
                organization_id=profile.organization_id,
                policy_row_id=policy_row_id,
                actor_user_id=profile.user_id,
                correlation_id=correlation,
            )
            self._emit_trace(
                uow,
                trace,
                organization_id=profile.organization_id,
                correlation_id=correlation,
            )
            materialize_version = request.version
            split = assembled.sick_split
            if split is None:
                raise ApplicationError("sick_split_missing", status=500)
            absence = self._materialize(
                uow,
                request,
                absence_type=absence_type,
                now=now,
                working_days=assembled.duration.working_days,
                coverage_alert=True,
                document_id=certificate_document_id,
                pay_split={
                    "employer_days": str(split.employer_days),
                    "cnas_days": str(split.cnas_days),
                    "cap_days": split.cap_days,
                },
                coverage_snapshot={
                    "ok": assembled.snapshot.value("coverage.ok"),
                    "required_staff": assembled.snapshot.value("coverage.required_staff"),
                    "present_staff": assembled.snapshot.value("coverage.present_staff"),
                    "shortfall": assembled.snapshot.value("coverage.shortfall"),
                },
                recorded_by_user_id=profile.user_id,
                recorded_at=now,
            )
            if request.version != materialize_version:
                uow.requests.save(request, expected_version=materialize_version)
            uow.payroll.add_many(
                _sick_payroll_rows(
                    split,
                    organization_id=profile.organization_id,
                    employee_id=profile.employee_id,
                    absence_id=absence.id,
                    now=now,
                )
            )
            self._emit(
                uow,
                request,
                organization_id=profile.organization_id,
                now=now,
                correlation_id=correlation,
            )
            self._emit(
                uow,
                absence,
                organization_id=profile.organization_id,
                now=now,
                correlation_id=correlation,
            )
            self._notify(
                uow,
                organization_id=profile.organization_id,
                recipient_user_id=self._manager_user_for(assembled),
                channel=NotificationChannel.IN_APP,
                template_key="notification.sick.recorded",
                payload={
                    "absence_id": str(absence.id),
                    "employee_id": str(profile.employee_id),
                    "coverage_alert": True,
                },
                related_entity_type="absence",
                related_entity_id=absence.id,
                now=now,
                locale=uow.request_read.user_locale(profile.user_id),
                correlation_id=correlation,
            )
            self._notify(
                uow,
                organization_id=profile.organization_id,
                recipient_user_id=self._manager_user_for(assembled),
                channel=NotificationChannel.EMAIL,
                template_key="notification.sick.recorded",
                payload={"absence_id": str(absence.id), "coverage_alert": True},
                related_entity_type="absence",
                related_entity_id=absence.id,
                now=now,
                locale=uow.request_read.user_locale(profile.user_id),
                correlation_id=correlation,
            )
            self._notify(
                uow,
                organization_id=profile.organization_id,
                recipient_user_id=profile.user_id,
                channel=NotificationChannel.IN_APP,
                template_key="notification.sick.recorded",
                payload={
                    "absence_id": str(absence.id),
                    "employer_days": int(split.employer_days),
                    "cnas_days": int(split.cnas_days),
                },
                related_entity_type="absence",
                related_entity_id=absence.id,
                now=now,
                locale=uow.request_read.user_locale(profile.user_id),
                correlation_id=correlation,
            )
            self._audit(
                uow,
                actor=profile,
                now=now,
                action="request.sick_record",
                entity_type="absence",
                entity_id=absence.id,
                after_state={
                    "status": request.status.value,
                    "employer_days": str(split.employer_days),
                    "cnas_days": str(split.cnas_days),
                    "trace_id": str(trace.trace_id),
                },
                request_id=request_id,
                correlation_id=correlation,
            )
            body = {
                "request": self._request_body(uow, request),
                "absence": {
                    "id": str(absence.id),
                    "employee_id": str(absence.employee_id),
                    "absence_type": "sick",
                    "date_range": {
                        "start_date": absence.starts_on.isoformat(),
                        "end_date": absence.ends_on.isoformat(),
                    },
                    "unit": absence.unit.value,
                    "days_count": float(absence.days_count),
                    "working_days_count": float(absence.working_days_count),
                    "hours_count": float(absence.hours_count),
                    "status": absence.status.value,
                    "request_id": str(request.id),
                    "document_id": None,
                    "coverage_alert": absence.coverage_alert,
                    "version": absence.version,
                },
                "split": {
                    "employer_paid_days": int(split.employer_days),
                    "cnas_paid_days": int(split.cnas_days),
                    "employer_paid_days_ytd": int(split.used_after[starts_on.year]),
                    "cap_remaining_days": max(
                        0, split.cap_days - int(split.used_after[starts_on.year])
                    ),
                    "policy_id": "sick_pay_split",
                    "policy_version": trace.policy_version,
                },
                "coverage_alert": {
                    "required": assembled.snapshot.value("coverage.required_staff"),
                    "available": assembled.snapshot.value("coverage.present_staff"),
                    "gap": assembled.snapshot.value("coverage.shortfall"),
                    "status": "covered" if assembled.snapshot.value("coverage.ok") else "uncovered",
                },
                "payroll_mapping": {
                    "export_kind": "borderou",
                    "pay_code": "SICK_ER",
                    "period": starts_on.strftime("%Y-%m"),
                },
                "trace_id": str(trace.trace_id),
            }
            result = self._complete(
                uow,
                profile=profile,
                idempotency_key=idempotency_key,
                body=body,
                status_code=201,
                now=now,
            )
            uow.commit()
            structlog.get_logger(__name__).info(
                "request.sick_recorded",
                request_id=str(request.id),
                absence_id=str(absence.id),
                trace_id=str(trace.trace_id),
            )
            return result

    def preview(
        self,
        *,
        actor_user_id: UUID,
        starts_on: date,
        ends_on: date,
        certificate_number: str,
        certificate_issued_on: date,
        certificate_document_id: UUID | None = None,
        request_id: str | None = None,
        request_id_header: str | None = None,
        correlation_id: UUID | None = None,
    ) -> dict[str, object]:
        """Evaluate the sick record without writing anything (agent dry_run)."""
        now = self._clock.now()
        correlation = self._correlation(correlation_id or request_id_header)
        with self._uow_factory() as uow:
            profile = self._actor(
                uow,
                actor_user_id,
                now,
                "leave.request.create",
                request_id=request_id,
                correlation_id=correlation,
            )
            if profile.employee_id is None:
                raise AuthorizationDenied("not_found", status=404)
            if not certificate_number.strip():
                raise ApplicationError("medical_certificate_required", status=422)
            absence_type = uow.absence_types.get_by_code(profile.organization_id, "sick")
            if absence_type is None:
                raise ApplicationError("unknown_absence_type", status=422)
            absence_type_id = uow.request_read.absence_type_id(
                profile.organization_id, absence_type.code.value
            )
            if absence_type_id is None:
                raise ApplicationError("unknown_absence_type", status=422)
            assembled = LeaveFactsAssembler(uow.request_read).assemble(
                LeaveRequestInput(
                    request_id=uuid4(),
                    employee_id=profile.employee_id,
                    requester_user_id=profile.user_id,
                    absence_type_id=absence_type_id,
                    absence_type=absence_type,
                    starts_on=starts_on,
                    ends_on=ends_on,
                    unit=AbsenceUnit.CALENDAR_DAYS,
                    submitted_at=_preview_submitted_at(now),
                    certificate_present=True,
                    document_ids=(),
                ),
                policy_documents=self._policies.documents(),
            )
            trace = self._trace(
                assembled,
                request_id=uuid4(),
                profile=profile,
                correlation_id=correlation,
                now=now,
            )
            if trace.request_status.value != RequestStatus.RECORDED.value:
                raise ApplicationError("sick_record_rejected", status=409)
            if assembled.sick_split is None:
                raise ApplicationError("sick_split_missing", status=500)
            payload = sick_preview_payload(assembled, trace)
            payload["trace"] = trace.to_payload()
            payload["facts_hash"] = trace.facts.facts_hash
            payload["policy_version"] = trace.policy_version
            return payload


class DecideRequest(_WorkflowUseCase):
    """Approve, reject or veto one request with SoD and subtree checks."""

    def execute(
        self,
        *,
        actor_user_id: UUID,
        request_id: UUID,
        decision: str,
        comment: str | None,
        alternative_id: str | None,
        expected_version: int,
        idempotency_key: str,
        request_hash: str,
        method: str,
        path: str,
        request_id_header: str | None = None,
        correlation_id: UUID | None = None,
    ) -> MutationResult:
        now = self._clock.now()
        correlation = self._correlation(correlation_id or request_id_header)
        with self._uow_factory() as uow:
            permission = "leave.request.veto" if decision == "veto" else "leave.request.decide"
            profile = self._actor(
                uow,
                actor_user_id,
                now,
                permission,
                request_id=request_id_header,
                correlation_id=correlation,
            )
            replay = self._claim(
                uow,
                profile=profile,
                idempotency_key=idempotency_key,
                request_hash=request_hash,
                method=method,
                path=path,
                now=now,
            )
            if replay is not None:
                return replay
            request = uow.requests.get(request_id)
            if request is None:
                raise ApplicationError("not_found", status=404)
            if request.version != expected_version:
                raise ApplicationError("version_mismatch", status=409)
            requester = uow.directory.load_profile(request.requested_by_user_id, now=now)
            if requester is None:
                raise ApplicationError("not_found", status=404)
            subtree = self._subtree(uow, profile)
            try:
                assert_employee_access(
                    profile.grant(),
                    permission=permission,
                    target_employee_id=request.subject_employee_id,
                    target_org_unit_id=request.org_unit_id,
                    own_employee_id=profile.employee_id,
                    subtree_unit_ids=subtree,
                )
                routed = request.current_approver_user_id if decision != "veto" else None
                assert_separation_of_duties(
                    actor_user_id=profile.user_id,
                    requester_user_id=request.requested_by_user_id,
                    requester_role_codes=requester.role_codes,
                    actor_role_codes=profile.role_codes,
                    routed_approver_user_id=routed,
                    acting_for_user_ids=tuple(
                        grant.delegator_user_id for grant in profile.delegated_grants
                    ),
                )
                if decision == "veto":
                    self._require_veto_actor(uow, profile=profile, request=request, now=now)
            except AuthorizationDenied as denied:
                self._audit(
                    uow,
                    actor=profile,
                    now=now,
                    action="request.decide.denied",
                    entity_type="request",
                    entity_id=request.id,
                    after_state={
                        "decision": decision,
                        "request_status": request.status.value,
                        "target_org_unit_id": str(request.org_unit_id),
                    },
                    request_id=request_id_header,
                    correlation_id=correlation,
                    outcome="denied",
                    error_code=denied.code,
                )
                uow.commit()
                raise
            before_version = request.version
            before_status = request.status.value
            selected_alternative = None
            if decision == "approve":
                selected_alternative = self._approve(
                    uow,
                    request,
                    profile=profile,
                    now=now,
                    comment=comment,
                    alternative_id=alternative_id,
                    correlation_id=correlation,
                )
            elif decision == "reject":
                request.reject(now=now, approver_user_id=profile.user_id, comment=comment or "")
                self._release(uow, request)
            elif decision == "veto":
                request.veto(now=now, actor_user_id=profile.user_id, reason=comment or "")
                self._reverse_balance(uow, request)
                absence = uow.absences.get_by_request(request.id)
                if absence is not None and absence.status.value in {"planned", "active"}:
                    expected = absence.version
                    absence.cancel(now=now, reason=comment)
                    uow.absences.save(absence, expected_version=expected)
                    self._emit(
                        uow,
                        absence,
                        organization_id=request.organization_id,
                        now=now,
                        correlation_id=correlation,
                    )
            else:
                raise ApplicationError("unknown_decision", status=422)
            self._emit(
                uow,
                request,
                organization_id=request.organization_id,
                now=now,
                correlation_id=correlation,
            )
            latest = uow.traces.latest_for_request(request.id)
            trace_id = latest.get("trace_id") if latest else None
            uow.requests.save(request, expected_version=before_version)
            self._notify(
                uow,
                organization_id=profile.organization_id,
                recipient_user_id=request.requested_by_user_id,
                channel=NotificationChannel.IN_APP,
                template_key=f"notification.leave.{decision}",
                payload={"request_id": str(request.id), "status": request.status.value},
                related_entity_type="request",
                related_entity_id=request.id,
                now=now,
                locale=uow.request_read.user_locale(request.requested_by_user_id),
                correlation_id=correlation,
            )
            self._audit(
                uow,
                actor=profile,
                now=now,
                action=f"request.{decision}",
                entity_type="request",
                entity_id=request.id,
                before_state={"status": before_status, "version": before_version},
                after_state={
                    "status": request.status.value,
                    "version": request.version,
                    "comment": comment,
                    "alternative_id": alternative_id,
                    "trace_id": str(trace_id) if trace_id else None,
                },
                request_id=request_id_header,
                correlation_id=correlation,
            )
            absence_after = uow.absences.get_by_request(request.id)
            body = {
                "request": self._request_body(uow, request),
                "approval": self._approval_body(request, profile.user_id),
                "absence": None
                if absence_after is None
                else self._absence_body(absence_after, _absence_type_code(uow, request)),
                "trace_id": str(trace_id) if trace_id is not None else str(request.id),
                "selected_alternative": (
                    {
                        "alternative_id": alternative_id,
                        "rank": (
                            int(str(selected_alternative["rank"]))
                            if selected_alternative is not None
                            else None
                        ),
                    }
                    if alternative_id is not None
                    else None
                ),
                "state_transition": {
                    "from": before_status,
                    "to": request.status.value,
                    "trigger": decision,
                },
                "sod_rule": "SoD-01",
            }
            result = self._complete(
                uow,
                profile=profile,
                idempotency_key=idempotency_key,
                body=body,
                status_code=200,
                now=now,
            )
            uow.commit()
            structlog.get_logger(__name__).info(
                "request.decided",
                request_id=str(request.id),
                decision=decision,
                status=request.status.value,
                trace_id=str(trace_id) if trace_id else None,
            )
            return result

    def preview(
        self,
        *,
        actor_user_id: UUID,
        request_id: UUID,
        decision: str,
        comment: str | None,
        alternative_id: str | None,
        expected_version: int,
        request_id_header: str | None = None,
        correlation_id: UUID | None = None,
    ) -> dict[str, object]:
        """Re-run permission and SoD checks without writing a decision."""
        now = self._clock.now()
        correlation = self._correlation(correlation_id or request_id_header)
        with self._uow_factory() as uow:
            permission = "leave.request.veto" if decision == "veto" else "leave.request.decide"
            profile = self._actor(
                uow,
                actor_user_id,
                now,
                permission,
                request_id=request_id_header,
                correlation_id=correlation,
            )
            request = uow.requests.get(request_id)
            if request is None:
                raise ApplicationError("not_found", status=404)
            if request.version != expected_version:
                raise ApplicationError("version_mismatch", status=409)
            requester = uow.directory.load_profile(request.requested_by_user_id, now=now)
            if requester is None:
                raise ApplicationError("not_found", status=404)
            subtree = self._subtree(uow, profile)
            assert_employee_access(
                profile.grant(),
                permission=permission,
                target_employee_id=request.subject_employee_id,
                target_org_unit_id=request.org_unit_id,
                own_employee_id=profile.employee_id,
                subtree_unit_ids=subtree,
            )
            routed = request.current_approver_user_id if decision != "veto" else None
            assert_separation_of_duties(
                actor_user_id=profile.user_id,
                requester_user_id=request.requested_by_user_id,
                requester_role_codes=requester.role_codes,
                actor_role_codes=profile.role_codes,
                routed_approver_user_id=routed,
                acting_for_user_ids=tuple(
                    grant.delegator_user_id for grant in profile.delegated_grants
                ),
            )
            if decision == "veto":
                self._require_veto_actor(uow, profile=profile, request=request, now=now)
            latest = uow.traces.latest_for_request(request.id) or {}
            next_status = {
                "veto": "vetoed",
                "reject": "rejected",
                "approve": (
                    "materialized"
                    if request.status.value in {"pending_manager", "pending_director"}
                    else "approved"
                ),
            }[decision]
            return {
                "request_id": str(request.id),
                "decision": decision,
                "current_status": request.status.value,
                "next_status": next_status,
                "expected_version": request.version,
                "alternative_id": alternative_id,
                "trace_id": latest.get("trace_id"),
                "warnings": [],
            }

    def _approve(
        self,
        uow: RequestUnitOfWork,
        request: Request,
        *,
        profile: AccessProfile,
        now: datetime,
        comment: str | None,
        alternative_id: str | None,
        correlation_id: UUID,
    ) -> dict[str, object] | None:
        selected_item: dict[str, object] | None = None
        if alternative_id is not None:
            latest = uow.traces.latest_for_request(request.id) or {}
            alternatives = latest.get("alternatives")
            items = alternatives.get("items", []) if isinstance(alternatives, dict) else []
            selected = next(
                (
                    item
                    for item in items
                    if isinstance(item, dict)
                    and alternative_id
                    in {
                        str(item.get("alternative_id")),
                        str(
                            uuid5(
                                NAMESPACE_URL,
                                f"staffloop:alternative:{item.get('alternative_id')}",
                            )
                        ),
                    }
                ),
                None,
            )
            if selected is None:
                raise ApplicationError("alternative_not_found", status=422)
            selected_item = selected
            request.starts_on = date.fromisoformat(str(selected["start_on"]))
            request.ends_on = date.fromisoformat(str(selected["end_on"]))
            charged = Decimal(str(selected.get("charged_amount", "0")))
            if request.unit is AbsenceUnit.HOURS:
                request.hours_count = charged
            else:
                request.days_count = charged
        request.approve(
            now=now,
            approver_user_id=profile.user_id,
            comment=comment,
            alternative_id=alternative_id,
            alternative_rank=(
                int(str(selected_item["rank"])) if selected_item is not None else None
            ),
        )
        if request.absence_type_id is None:
            raise ApplicationError("unknown_absence_type", status=500)
        absence_type = uow.request_read.absence_type(
            request.organization_id, request.absence_type_id
        )
        if absence_type is None:
            raise ApplicationError("unknown_absence_type", status=500)
        self._reserve(uow, request, absence_type=absence_type, now=now)
        absence = uow.absences.get_by_request(request.id)
        if absence is None:
            absence = self._materialize(
                uow,
                request,
                absence_type=absence_type,
                now=now,
                working_days=_working_days(request, absence_type),
                coverage_alert=absence_type.coverage_alert,
            )
            self._consume(uow, request)
            self._emit(
                uow,
                absence,
                organization_id=request.organization_id,
                now=now,
                correlation_id=correlation_id,
            )
        return selected_item

    @staticmethod
    def _requires_exception(uow: RequestUnitOfWork, request: Request) -> bool:
        latest = uow.traces.latest_for_request(request.id)
        if latest is None:
            return False
        if latest.get("reason_code") in {"COVERAGE_CONFLICT", "BLACKOUT_CONFLICT"}:
            return True
        facts = latest.get("facts_snapshot")
        if isinstance(facts, list):
            values = {
                item.get("fact"): item.get("value") for item in facts if isinstance(item, dict)
            }
            return values.get("coverage.ok") is False or values.get("blackout.active") is True
        return False

    @staticmethod
    def _subtree(uow: RequestUnitOfWork, profile: AccessProfile) -> tuple[UUID, ...]:
        if not profile.org_unit_ids:
            return ()
        return uow.directory.subtree_unit_ids(profile.org_unit_ids[0])

    def _require_veto_actor(
        self,
        uow: RequestUnitOfWork,
        *,
        profile: AccessProfile,
        request: Request,
        now: datetime,
    ) -> None:
        if profile.employee_id is None:
            raise AuthorizationDenied("sod_route_mismatch")
        if not ({"manager", "director"} & set(profile.role_codes)):
            raise AuthorizationDenied("sod_route_mismatch")
        approval = uow.request_read.approval_data(
            organization_id=request.organization_id,
            requester_employee_id=request.subject_employee_id,
            on_date=request.starts_on or now.date(),
            absence_type=_absence_type_code(uow, request),
            now=now,
        )
        if str(profile.employee_id) not in approval.people:
            raise AuthorizationDenied("sod_route_mismatch")


def _preview_submitted_at(now: datetime) -> datetime:
    """Stable per-day submission instant for a dry_run preview.

    The exact wall-clock second is not a business fact for the notice/retroactive rules;
    using midnight keeps the preview hash stable between dry_run and confirm on the same
    day while still making a next-day confirm stale.
    """
    return now.replace(hour=0, minute=0, second=0, microsecond=0)


def _iso(value: object) -> str:
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, date):
        return value.isoformat()
    return str(value)


def leave_preview_payload(assembled: Any, trace: Any) -> dict[str, object]:
    """Deterministic preview shared by the API and the agent dry_run."""
    coverage = assembled.data.coverage.result
    balance = assembled.data.balance
    available = balance.available_days if balance is not None else Decimal("0")
    charged = assembled.duration.charged_amount
    route = trace.request_status.value
    balance_after = available - (charged if route not in {"rejected", "recorded"} else Decimal("0"))
    return {
        "route": route,
        "evaluation": {
            "outcome": trace.outcome.value,
            "policy_id": trace.policy_id,
            "policy_version": trace.policy_version,
            "trace_id": str(trace.trace_id),
            "alternatives": trace.alternatives.to_payload()["items"],
            "warnings": [],
            "required_documents": sorted(
                str(item) for item in _iterable(assembled.snapshot.value("document.missing_types"))
            ),
        },
        "balance_after": float(balance_after),
        "coverage": {
            "required": coverage.required_staff,
            "available": coverage.present_staff,
            "gap": coverage.shortfall,
            "status": (
                "uncovered"
                if not coverage.ok
                else ("at_risk" if coverage.soft_alerts else "covered")
            ),
        },
        "absence_preview": {
            "date_range": {
                "start_date": _iso(trace.facts.value("request.starts_on")),
                "end_date": _iso(trace.facts.value("request.ends_on")),
            },
            "days": float(charged),
            "unit": assembled.duration.unit.value,
        },
        "veto_deadline": (
            trace.veto.veto_until.isoformat() if trace.veto.veto_until is not None else None
        ),
        "warnings": [],
    }


def sick_preview_payload(assembled: Any, trace: Any) -> dict[str, object]:
    """Deterministic sick preview (split, coverage alert and payroll mapping)."""
    split = assembled.sick_split
    coverage = assembled.data.coverage.result
    assert split is not None
    starts_on = str(trace.facts.value("request.starts_on"))
    year = int(starts_on[:4])
    return {
        "status": "recorded",
        "split": {
            "employer_paid_days": int(split.employer_days),
            "cnas_paid_days": int(split.cnas_days),
            "employer_paid_days_ytd": int(split.used_after.get(year, Decimal("0"))),
            "policy_id": "sick_pay_split",
            "policy_version": trace.policy_version,
        },
        "coverage_alert": {
            "required": coverage.required_staff,
            "available": coverage.present_staff,
            "gap": coverage.shortfall,
            "status": "covered" if coverage.ok else "uncovered",
        },
        "payroll_mapping": {
            "export_kind": "borderou",
            "pay_code": "SICK_ER",
            "period": starts_on[:7],
        },
        "warnings": [],
    }


def _charge_fields(unit: AbsenceUnit, charged: Decimal) -> tuple[Decimal, Decimal]:
    if unit is AbsenceUnit.HOURS:
        return Decimal("0"), charged
    return charged, Decimal("0")


def _working_days(request: Request, absence_type: AbsenceType) -> int:
    if request.starts_on is None or request.ends_on is None:
        return 0
    return sum(
        1
        for day in range((request.ends_on - request.starts_on).days + 1)
        if (request.starts_on + timedelta(days=day)).isoweekday() <= 5
    )


def _iterable(value: object) -> tuple[object, ...]:
    if isinstance(value, (list, tuple)):
        return tuple(value)
    return ()


def _absence_type_code(uow: RequestUnitOfWork, request: Request) -> str:
    if request.absence_type_id is None:
        return "annual"
    absence_type = uow.request_read.absence_type(request.organization_id, request.absence_type_id)
    return absence_type.code.value if absence_type is not None else "annual"


def _sick_payroll_rows(
    split: SickSplit,
    *,
    organization_id: UUID,
    employee_id: UUID,
    absence_id: UUID,
    now: datetime,
) -> tuple[PayrollExportRow, ...]:
    """One row per payer and calendar year; a year-crossing episode never merges years."""
    grouped: dict[tuple[int, str], list] = {}
    for segment in split.segments:
        key = (segment.year, segment.payer.value)
        grouped.setdefault(key, []).append(segment)
    rows: list[PayrollExportRow] = []
    for (_year, payer), segments in sorted(grouped.items()):
        pay_code = SICK_EMPLOYER_CODE if payer == "employer" else SICK_CNAS_CODE
        rows.append(
            PayrollExportRow.for_absence(
                row_id=uuid4(),
                organization_id=organization_id,
                employee_id=employee_id,
                absence_id=absence_id,
                absence_type_code=AbsenceCode.SICK,
                starts_on=min(segment.day for segment in segments),
                days=Decimal(len(segments)),
                now=now,
                pay_code=pay_code,
            )
        )
    return tuple(rows)
