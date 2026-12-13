"""Read use cases for the request inbox and the replayable decision trace (T06)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from uuid import UUID

from staffloop.application.absences.policy_replay import document_with_persisted_rules
from staffloop.application.absences.ports import (
    RequestUnitOfWork,
)
from staffloop.application.absences.workflow import _WorkflowUseCase
from staffloop.application.ports.identity import AccessProfile, ApplicationError
from staffloop.domain.identity_access.access import AuthorizationDenied
from staffloop.domain.policy.replay import ReplayResult, replay


@dataclass(frozen=True, slots=True)
class TraceView:
    request_id: UUID
    trace: dict[str, object]
    replay: ReplayResult | None


class ListMyRequests(_WorkflowUseCase):
    """Own request list (employee cabinet)."""

    def execute(
        self,
        *,
        actor_user_id: UUID,
        request_id: str | None = None,
    ) -> tuple[dict[str, object], ...]:
        now = self._clock.now()
        with self._uow_factory() as uow:
            profile = self._actor(
                uow, actor_user_id, now, "leave.request.read_own", request_id=request_id
            )
            rows = uow.requests.list_for_requester(profile.user_id)
            self._audit(
                uow,
                actor=profile,
                now=now,
                action="read_access_self",
                entity_type="request",
                entity_id=None,
                after_state={"count": len(rows)},
                request_id=request_id,
            )
            body = tuple(self._request_body(uow, row) for row in rows)
            uow.commit()
            return body


class ListManagerInbox(_WorkflowUseCase):
    """Requests awaiting the caller, with the ranked alternatives from the trace."""

    def execute(
        self,
        *,
        actor_user_id: UUID,
        request_id: str | None = None,
    ) -> tuple[dict[str, object], ...]:
        now = self._clock.now()
        with self._uow_factory() as uow:
            profile = self._actor(
                uow, actor_user_id, now, "leave.request.read_team", request_id=request_id
            )
            rows = uow.requests.list_for_approver(
                profile.user_id,
                statuses=("pending_manager", "pending_director", "auto_approved"),
            )
            if profile.org_unit_ids:
                vetoable = uow.requests.list_for_veto(
                    profile.organization_id,
                    org_unit_ids=uow.directory.subtree_unit_ids(profile.org_unit_ids[0]),
                    now=now,
                )
                seen = {row.id for row in rows}
                rows = rows + tuple(row for row in vetoable if row.id not in seen)
            items: list[dict[str, object]] = []
            for row in rows:
                request_body = self._request_body(uow, row)
                latest = uow.traces.latest_for_request(row.id) or {}
                alternatives = latest.get("alternatives")
                approval = row.approvals[-1] if row.approvals else None
                requester = uow.directory.load_profile(row.requested_by_user_id, now=now)
                delegated_name = None
                delegated_user_id = (
                    approval.delegated_from_user_id if approval is not None else None
                )
                if delegated_user_id is not None:
                    delegated = uow.directory.load_profile(delegated_user_id, now=now)
                    delegated_name = delegated.display_name if delegated is not None else None
                item: dict[str, object] = {
                    "request": request_body,
                    "approval": (
                        {
                            "id": str(approval.id),
                            "request_id": str(approval.request_id),
                            "approver_user_id": str(approval.approver_user_id),
                            "step_no": approval.step_no,
                            "is_fallback": approval.is_fallback,
                            "delegated_from_user_id": (
                                str(approval.delegated_from_user_id)
                                if approval.delegated_from_user_id
                                else None
                            ),
                            "status": approval.status.value,
                            "decided_at": (
                                approval.decided_at.isoformat() if approval.decided_at else None
                            ),
                            "comment": approval.comment,
                            "version": approval.version,
                        }
                        if approval is not None
                        else {
                            "id": str(row.id),
                            "request_id": str(row.id),
                            "approver_user_id": str(row.current_approver_user_id),
                            "step_no": 1,
                            "is_fallback": False,
                            "delegated_from_user_id": None,
                            "status": "pending",
                            "decided_at": None,
                            "comment": None,
                            "version": 0,
                        }
                    ),
                    "alternatives": (
                        list(alternatives.get("items", []))
                        if isinstance(alternatives, dict)
                        else []
                    ),
                    "trace_id": latest.get("trace_id"),
                    "reason_code": latest.get("reason_code"),
                    "outcome": latest.get("outcome"),
                    "requester_name": requester.display_name if requester is not None else "",
                    "requester_email": requester.email if requester is not None else "",
                    "delegated_from_name": delegated_name,
                }
                items.append(item)
            self._audit(
                uow,
                actor=profile,
                now=now,
                action="read_access_team",
                entity_type="request",
                entity_id=None,
                after_state={"count": len(rows)},
                request_id=request_id,
            )
            uow.commit()
            return tuple(items)


class ReadRequestTrace(_WorkflowUseCase):
    """Read a stored trace and replay it against its immutable policy version."""

    def execute(
        self,
        *,
        actor_user_id: UUID,
        request_id: UUID,
        correlation_id: str | None = None,
    ) -> TraceView:
        now = self._clock.now()
        with self._uow_factory() as uow:
            profile = uow.directory.load_profile(actor_user_id, now=now)
            if profile is None or not profile.is_active:
                raise AuthorizationDenied("forbidden")
            if "accountant" in profile.role_codes:
                raise AuthorizationDenied("forbidden")
            request = uow.requests.get(request_id)
            if request is None:
                raise ApplicationError("not_found", status=404)
            if not self._can_read(uow, profile, request):
                raise AuthorizationDenied("not_found", status=404)
            traces = uow.traces.list_for_request(request.id)
            if not traces:
                raise ApplicationError("not_found", status=404)
            payload = dict(traces[0])
            replay_result = self._replay_payload(uow, payload)
            self._audit(
                uow,
                actor=profile,
                now=now,
                action="trace.read",
                entity_type="request",
                entity_id=request.id,
                after_state={"trace_id": payload.get("trace_id")},
                request_id=correlation_id,
            )
            uow.commit()
            return TraceView(
                request_id=request.id,
                trace=payload,
                replay=replay_result,
            )

    def _can_read(self, uow: RequestUnitOfWork, profile: AccessProfile, request: Any) -> bool:
        if request.requested_by_user_id == profile.user_id:
            return True
        if {"hr", "director", "owner"} & set(profile.role_codes):
            return True
        if not {"manager"} & set(profile.role_codes):
            return False
        if not profile.org_unit_ids:
            return False
        subtree = uow.directory.subtree_unit_ids(profile.org_unit_ids[0])
        return request.org_unit_id in subtree

    def _replay_payload(
        self, uow: RequestUnitOfWork, payload: dict[str, object]
    ) -> ReplayResult | None:
        policy_id = payload.get("policy_id")
        version = payload.get("policy_version")
        if not isinstance(policy_id, str) or not isinstance(version, int):
            return None
        document = next(
            (
                item
                for item in self._policies.documents()
                if item.policy_id == policy_id and item.version == version
            ),
            None,
        )
        if document is None:
            return None
        rows = uow.request_read.policy_rules(policy_id, version)
        document = document_with_persisted_rules(document, rows)
        return replay(payload, document)
