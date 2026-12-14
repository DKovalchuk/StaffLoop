"""Hiring pipeline use cases: requisitions, candidates, CV profile, interviews, scorecards.

Every mutation authorizes the actor, claims the idempotency key, writes the aggregate, the
audit entry and the domain events in one transaction, and completes the key with the response
body. Reads audit ``read_access`` as well (SPEC/04 x-audit).
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from staffloop.application.hiring.common import (
    HiringMutation,
    HiringUseCase,
    hr_allowed,
    require_actor_employee,
)
from staffloop.application.hiring.views import (
    candidate_board_view,
    candidate_scoped_view,
    candidate_view,
    cv_parse_view,
    interview_view,
    page_meta,
    requisition_board_view,
    requisition_form_options_view,
    requisition_view,
    scorecard_view,
)
from staffloop.application.ports.hiring import CalendarProvider
from staffloop.application.ports.identity import (
    ApplicationError,
    UnitOfWork,
    UnitOfWorkFactory,
)
from staffloop.core.clock import Clock
from staffloop.domain.availability.calendar import HolidayCalendar
from staffloop.domain.availability.interview_slots import (
    InterviewPanelMember,
    InterviewSlotRequest,
    find_interview_slots,
)
from staffloop.domain.hiring.candidate import (
    Candidate,
    CandidateStatus,
    Interview,
    InterviewMode,
    ProposedSlot,
    Recommendation,
)
from staffloop.domain.hiring.cv_profile import CvProfile
from staffloop.domain.hiring.requisition import Requisition
from staffloop.domain.people.contract import ContractTerm
from staffloop.domain.shared.errors import DomainError
from staffloop.domain.shared.value_objects import DateRange, Fte, Money

LOCAL = ZoneInfo("Europe/Chisinau")

REQUISITION_MANAGE = "hiring.requisition.manage"
CANDIDATE_READ = "hiring.candidate.read"
CANDIDATE_MANAGE = "hiring.candidate.manage"
INTERVIEW_MANAGE = "hiring.interview.manage"
OFFER_MANAGE = "hiring.offer.manage"


def _money(amount: Decimal, currency: str) -> Money:
    return Money(amount=amount, currency=currency)


def _active_interview(candidate: Candidate) -> Interview | None:
    for interview in candidate.interviews:
        if interview.completed_at is None and interview.cancelled_at is None:
            return interview
    return None


class CreateRequisition(HiringUseCase):
    def execute(
        self,
        *,
        actor_user_id: UUID,
        title: str,
        org_unit_id: UUID,
        position_id: UUID,
        headcount: int,
        term_type: ContractTerm,
        fte: Decimal,
        salary_min: Decimal | None,
        salary_max: Decimal | None,
        currency: str,
        target_start_date: date,
        reason: str,
        hiring_manager_employee_id: UUID,
        idempotency_key: str,
        request_hash: str,
        method: str,
        path: str,
        request_id: str | None = None,
    ) -> HiringMutation:
        now = self._now()
        with self._uow_factory() as uow:
            actor = self._require_hr(
                uow,
                user_id=actor_user_id,
                permission=REQUISITION_MANAGE,
                now=now,
                request_id=request_id,
            )
            replay = uow.idempotency.begin(
                organization_id=actor.organization_id,
                principal_id=actor.user_id,
                method=method,
                path=path,
                key=idempotency_key,
                request_hash=request_hash,
                now=now,
                ttl=self._ttl(),
            )
            if replay is not None:
                return HiringMutation(
                    body=dict(replay.response_body or {}),
                    status_code=replay.response_status or 201,
                    replayed=True,
                )
            if not uow.provisioning.org_unit_exists(
                organization_id=actor.organization_id, org_unit_id=org_unit_id
            ):
                raise ApplicationError("validation_failed", status=422)
            if not uow.provisioning.position_exists(
                organization_id=actor.organization_id, position_id=position_id
            ):
                raise ApplicationError("validation_failed", status=422)
            manager = uow.directory.employee(hiring_manager_employee_id)
            if manager is None or manager.organization_id != actor.organization_id:
                raise ApplicationError("validation_failed", status=422)
            requisition = Requisition.open(
                requisition_id=uuid4(),
                organization_id=actor.organization_id,
                org_unit_id=org_unit_id,
                position_id=position_id,
                code=uow.requisitions.next_code(
                    organization_id=actor.organization_id, year=now.year
                ),
                title=title,
                headcount=headcount,
                term_type=term_type,
                fte=Fte(fte),
                salary_min=_money(salary_min or Decimal("0"), currency),
                salary_max=_money(salary_max or Decimal("0"), currency),
                reason=reason,
                hiring_manager_employee_id=hiring_manager_employee_id,
                requested_by_user_id=actor.user_id,
                approved_by_user_id=actor.user_id,
                target_start_date=target_start_date,
                now=now,
            )
            uow.requisitions.add(requisition)
            self._audit(
                uow,
                profile=actor,
                now=now,
                action="requisition.create",
                entity_type="requisition",
                entity_id=requisition.id,
                after_state={"code": requisition.code, "title": requisition.title},
                request_id=request_id,
            )
            self._publish(uow, requisition, organization_id=actor.organization_id)
            body = requisition_view(requisition, filled_count=0)
            uow.idempotency.complete(
                principal_id=actor.user_id,
                key=idempotency_key,
                response_status=201,
                response_body=body,
                now=now,
            )
            uow.commit()
        return HiringMutation(body=body, status_code=201)


class ListRequisitions(HiringUseCase):
    def execute(
        self,
        *,
        actor_user_id: UUID,
        org_unit_id: UUID | None,
        open_only: bool,
        page: int,
        page_size: int,
        request_id: str | None = None,
        include_board: bool = False,
    ) -> dict[str, Any]:
        now = self._now()
        with self._uow_factory() as uow:
            actor = self._require_hr(
                uow,
                user_id=actor_user_id,
                permission=REQUISITION_MANAGE,
                now=now,
                request_id=request_id,
            )
            items, total = uow.requisitions.list_page(
                organization_id=actor.organization_id,
                org_unit_id=org_unit_id,
                open_only=open_only,
                page=page,
                page_size=page_size,
            )
            counts = uow.requisitions.filled_counts([item.id for item in items])
            board: dict[str, Any] | None = None
            if include_board:
                options = uow.requisitions.form_options(organization_id=actor.organization_id)
                candidate_counts = uow.requisitions.candidate_counts([item.id for item in items])
                unit_names = {item.value: item.label for item in options.org_units}
                position_names = {item.value: item.label for item in options.positions}
                board = {
                    "items": [
                        requisition_board_view(
                            item,
                            now=now,
                            org_unit_name=unit_names.get(str(item.org_unit_id), ""),
                            position_name=(
                                position_names.get(str(item.position_id))
                                if item.position_id is not None
                                else None
                            ),
                            filled_count=counts.get(item.id, 0),
                            candidate_count=candidate_counts.get(item.id, 0),
                        )
                        for item in items
                    ],
                    "meta": page_meta(page=page, page_size=page_size, total=total),
                    "options": requisition_form_options_view(options),
                }
            self._audit(
                uow,
                profile=actor,
                now=now,
                action="read_access",
                entity_type="requisition",
                entity_id=None,
                request_id=request_id,
            )
            uow.commit()
            if board is not None:
                return board
            return {
                "items": [
                    requisition_view(item, filled_count=counts.get(item.id, 0)) for item in items
                ],
                "meta": page_meta(page=page, page_size=page_size, total=total),
            }


class CreateCandidate(HiringUseCase):
    def execute(
        self,
        *,
        actor_user_id: UUID,
        requisition_id: UUID,
        first_name: str,
        last_name: str,
        email: str,
        phone: str | None,
        source: str,
        locale: str,
        profile: CvProfile | None,
        idempotency_key: str,
        request_hash: str,
        method: str,
        path: str,
        request_id: str | None = None,
    ) -> HiringMutation:
        now = self._now()
        with self._uow_factory() as uow:
            actor = self._require_hr(
                uow,
                user_id=actor_user_id,
                permission=CANDIDATE_MANAGE,
                now=now,
                request_id=request_id,
            )
            replay = uow.idempotency.begin(
                organization_id=actor.organization_id,
                principal_id=actor.user_id,
                method=method,
                path=path,
                key=idempotency_key,
                request_hash=request_hash,
                now=now,
                ttl=self._ttl(),
            )
            if replay is not None:
                return HiringMutation(
                    body=dict(replay.response_body or {}),
                    status_code=replay.response_status or 201,
                    replayed=True,
                )
            requisition = uow.requisitions.get(requisition_id)
            if requisition is None or not requisition.is_open:
                raise ApplicationError("validation_failed", status=422)
            candidate = Candidate.apply(
                candidate_id=uuid4(),
                organization_id=actor.organization_id,
                requisition_id=requisition.id,
                first_name=first_name,
                last_name=last_name,
                email=email,
                phone=phone,
                source=source,
                profile=profile,
                applied_at=now,
            )
            uow.candidates.add(candidate)
            self._audit(
                uow,
                profile=actor,
                now=now,
                action="candidate.create",
                entity_type="candidate",
                entity_id=candidate.id,
                after_state={
                    "requisition_id": str(requisition.id),
                    "status": candidate.status.value,
                    "has_profile": profile is not None,
                },
                request_id=request_id,
            )
            self._publish(uow, candidate, organization_id=actor.organization_id)
            body = candidate_view(candidate)
            uow.idempotency.complete(
                principal_id=actor.user_id,
                key=idempotency_key,
                response_status=201,
                response_body=body,
                now=now,
            )
            uow.commit()
        return HiringMutation(body=body, status_code=201)


class ListCandidates(HiringUseCase):
    @staticmethod
    def _offer_schedules(
        uow: Any, *, organization_id: UUID, items: list[Any]
    ) -> list[dict[str, str]]:
        """F-13 choices for the wizard: active schedules matching the requisition FTE."""
        if not items:
            return []
        requisition = uow.requisitions.get(items[0].requisition_id)
        if requisition is None:
            return []
        return [
            {"value": option.value, "label": option.label}
            for option in uow.provisioning.active_schedules(
                organization_id=organization_id, fte=requisition.fte.value
            )
        ]

    def execute(
        self,
        *,
        actor_user_id: UUID,
        requisition_id: UUID | None,
        candidate_id: UUID | None,
        interview_id: UUID | None,
        assigned_to_me: bool,
        status: str | None,
        query: str | None,
        page: int,
        page_size: int,
        request_id: str | None = None,
        include_board: bool = False,
        include_scoped: bool = False,
    ) -> dict[str, Any]:
        now = self._now()
        with self._uow_factory() as uow:
            actor = self._profile(uow, actor_user_id)
            hr_read = hr_allowed(actor, CANDIDATE_READ)
            if hr_read:
                items, total = uow.candidates.list_page(
                    organization_id=actor.organization_id,
                    requisition_id=requisition_id,
                    candidate_id=candidate_id,
                    status=status,
                    query=query,
                    page=page,
                    page_size=page_size,
                )
                board: dict[str, Any] | None = None
                if include_board:
                    summaries = {
                        summary.requisition_id: summary
                        for summary in uow.requisitions.requisition_summaries(
                            organization_id=actor.organization_id
                        )
                    }
                    board = {
                        "items": [
                            candidate_board_view(
                                item,
                                requisition_title=(
                                    summaries[item.requisition_id].title
                                    if item.requisition_id in summaries
                                    else ""
                                ),
                                requisition_open=(
                                    summaries[item.requisition_id].is_open
                                    if item.requisition_id in summaries
                                    else False
                                ),
                                viewer_user_id=actor.user_id,
                                viewer_employee_id=actor.employee_id,
                            )
                            for item in items
                        ],
                        "meta": page_meta(page=page, page_size=page_size, total=total),
                        "counts": uow.candidates.status_counts(
                            organization_id=actor.organization_id
                        ),
                        "requisitions": [
                            {"value": str(summary.requisition_id), "label": summary.title}
                            for summary in summaries.values()
                            if summary.is_open
                        ],
                        "interviewers": [
                            {"value": option.value, "label": option.label}
                            for option in uow.candidates.interviewer_options(
                                organization_id=actor.organization_id
                            )
                        ],
                        "offer_schedules": self._offer_schedules(
                            uow, organization_id=actor.organization_id, items=items
                        )
                        if candidate_id is not None
                        else [],
                    }
                self._audit(
                    uow,
                    profile=actor,
                    now=now,
                    action="read_access",
                    entity_type="candidate",
                    entity_id=candidate_id,
                    request_id=request_id,
                )
                uow.commit()
                if board is not None:
                    return board
                return {
                    "items": [
                        candidate_view(
                            item,
                            viewer_user_id=actor.user_id,
                            interview_id=interview_id,
                        )
                        for item in items
                    ],
                    "meta": page_meta(page=page, page_size=page_size, total=total),
                }
            if interview_id is None and candidate_id is None:
                self._audit_denial(
                    uow,
                    organization_id=actor.organization_id,
                    user_id=actor.user_id,
                    now=now,
                    action="candidate.read",
                    denied=ApplicationError("forbidden", status=403),
                    request_id=request_id,
                )
                raise ApplicationError("forbidden", status=403)
            employee_id = require_actor_employee(actor)
            candidate = (
                uow.candidates.get_by_interview(interview_id)
                if interview_id is not None
                else uow.candidates.get(candidate_id)
                if candidate_id is not None
                else None
            )
            if candidate is None:
                raise ApplicationError("not_found", status=404)
            assigned_interview: Interview | None = None
            for item in candidate.interviews:
                if employee_id in item.interviewer_employee_ids and (
                    interview_id is None or item.id == interview_id
                ):
                    assigned_interview = item
                    break
            if assigned_interview is None:
                raise ApplicationError("not_found", status=404)
            self._audit(
                uow,
                profile=actor,
                now=now,
                action="read_access",
                entity_type="candidate",
                entity_id=candidate.id,
                after_state={"interview_id": str(assigned_interview.id)},
                request_id=request_id,
            )
            uow.commit()
            if include_scoped:
                return {
                    "items": [
                        candidate_scoped_view(
                            candidate,
                            interview_id=assigned_interview.id,
                            viewer_user_id=actor.user_id,
                        )
                    ],
                    "meta": page_meta(page=1, page_size=1, total=1),
                }
            return {
                "items": [
                    candidate_view(
                        candidate,
                        viewer_user_id=actor.user_id,
                        interview_id=assigned_interview.id,
                    )
                ],
                "meta": page_meta(page=1, page_size=1, total=1),
            }


class ParseCv(HiringUseCase):
    """Offline-safe CV parsing boundary; the LLM adapter is T11.

    Without an adapter, or under ``OFFLINE=1``, the endpoint returns a degraded empty profile
    (200) so the human can enter the profile manually. ``force_llm`` fails 503 instead.
    """

    def execute(
        self,
        *,
        actor_user_id: UUID,
        candidate_id: UUID,
        document_id: UUID | None,
        advance_to_screening: bool,
        force_llm: bool,
        offline: bool,
        idempotency_key: str,
        request_hash: str,
        method: str,
        path: str,
        request_id: str | None = None,
    ) -> HiringMutation:
        now = self._now()
        with self._uow_factory() as uow:
            actor = self._require_hr(
                uow,
                user_id=actor_user_id,
                permission=CANDIDATE_MANAGE,
                now=now,
                request_id=request_id,
            )
            replay = uow.idempotency.begin(
                organization_id=actor.organization_id,
                principal_id=actor.user_id,
                method=method,
                path=path,
                key=idempotency_key,
                request_hash=request_hash,
                now=now,
                ttl=self._ttl(),
            )
            if replay is not None:
                return HiringMutation(
                    body=dict(replay.response_body or {}),
                    status_code=replay.response_status or 200,
                    replayed=True,
                )
            candidate = uow.candidates.get(candidate_id)
            if candidate is None:
                raise ApplicationError("not_found", status=404)
            if force_llm:
                # T11 owns the provider adapter; until it lands every forced LLM parse fails
                # closed instead of pretending to have parsed the document.
                raise ApplicationError("ai_unavailable", status=503)
            if candidate.cv_profile is None or advance_to_screening:
                loaded_version = candidate.version
                candidate.attach_profile(
                    candidate.cv_profile or CvProfile(summary=""),
                    now=now,
                    advance=advance_to_screening,
                )
                uow.candidates.save(candidate, expected_version=loaded_version)
            body = cv_parse_view(
                candidate=candidate,
                profile=candidate.cv_profile or CvProfile(),
                degraded=offline or True,
                model=None,
            )
            self._audit(
                uow,
                profile=actor,
                now=now,
                action="candidate.cv_parse",
                entity_type="candidate",
                entity_id=candidate.id,
                after_state={
                    "degraded": True,
                    "document_id": str(document_id) if document_id else None,
                },
                request_id=request_id,
            )
            uow.idempotency.complete(
                principal_id=actor.user_id,
                key=idempotency_key,
                response_status=200,
                response_body=body,
                now=now,
            )
            uow.commit()
        return HiringMutation(body=body, status_code=200)


class AttachManualProfile(HiringUseCase):
    """F-10 manual CV entry: attach a citation-free profile to an existing candidate.

    The profile is the human-entered fallback; the domain marks it ``is_manual`` (no
    citations) and keeps the aggregate in its current status unless the caller advances it.
    """

    def execute(
        self,
        *,
        actor_user_id: UUID,
        candidate_id: UUID,
        current_role: str,
        years: int,
        skills: tuple[str, ...],
        notes: str,
        idempotency_key: str,
        request_hash: str,
        method: str,
        path: str,
        request_id: str | None = None,
    ) -> HiringMutation:
        now = self._now()
        with self._uow_factory() as uow:
            actor = self._require_hr(
                uow,
                user_id=actor_user_id,
                permission=CANDIDATE_MANAGE,
                now=now,
                request_id=request_id,
            )
            replay = uow.idempotency.begin(
                organization_id=actor.organization_id,
                principal_id=actor.user_id,
                method=method,
                path=path,
                key=idempotency_key,
                request_hash=request_hash,
                now=now,
                ttl=self._ttl(),
            )
            if replay is not None:
                return HiringMutation(
                    body=dict(replay.response_body or {}),
                    status_code=replay.response_status or 200,
                    replayed=True,
                )
            candidate = uow.candidates.get(candidate_id)
            if candidate is None:
                raise ApplicationError("not_found", status=404)
            profile = CvProfile(
                summary=notes,
                skills=skills,
                experience=({"title": current_role, "years": years},),
            )
            loaded_version = candidate.version
            candidate.attach_profile(profile, now=now, advance=False)
            uow.candidates.save(candidate, expected_version=loaded_version)
            self._audit(
                uow,
                profile=actor,
                now=now,
                action="candidate.profile.manual",
                entity_type="candidate",
                entity_id=candidate.id,
                after_state={"manual": True, "skills": len(skills)},
                request_id=request_id,
            )
            body = candidate_view(candidate)
            uow.idempotency.complete(
                principal_id=actor.user_id,
                key=idempotency_key,
                response_status=200,
                response_body=body,
                now=now,
            )
            uow.commit()
        return HiringMutation(body=body, status_code=200)


def _panel_members(
    uow: UnitOfWork, interviewer_employee_ids: tuple[UUID, ...]
) -> tuple[InterviewPanelMember, ...]:
    schedule_ids = uow.scheduling.employee_schedule_ids(interviewer_employee_ids)
    missing = [item for item in interviewer_employee_ids if item not in schedule_ids]
    if missing:
        raise ApplicationError("validation_failed", status=422)
    schedules = uow.scheduling.schedules(tuple(schedule_ids.values()))
    members: list[InterviewPanelMember] = []
    for employee_id in interviewer_employee_ids:
        schedule = schedules.get(schedule_ids[employee_id])
        if schedule is None:
            raise ApplicationError("validation_failed", status=422)
        members.append(InterviewPanelMember(employee_id=employee_id, schedules=(schedule,)))
    return tuple(members)


def _slot_window(slots: tuple[ProposedSlot, ...]) -> DateRange:
    starts = sorted(slot.start_at.astimezone(LOCAL) for slot in slots)
    ends = sorted(slot.end_at.astimezone(LOCAL) for slot in slots)
    return DateRange(starts_on=starts[0].date(), ends_on=ends[-1].date())


def _calendar_for(window: DateRange, calendars: CalendarProvider) -> HolidayCalendar:
    if window.starts_on.year != window.ends_on.year:
        raise ApplicationError("validation_failed", status=422)
    try:
        return calendars(window.starts_on.year)
    except DomainError as error:
        raise ApplicationError("validation_failed", status=422) from error


class ProposeInterviewSlots(HiringUseCase):
    """Server-side slot search used by the hiring page and by the acceptance scenario."""

    def __init__(
        self, uow_factory: UnitOfWorkFactory, *, clock: Clock, calendars: CalendarProvider
    ) -> None:
        super().__init__(uow_factory, clock=clock)
        self._calendars = calendars

    def execute(
        self,
        *,
        actor_user_id: UUID,
        interviewer_employee_ids: tuple[UUID, ...],
        window: DateRange,
        duration_minutes: int = 60,
        request_id: str | None = None,
    ) -> tuple[dict[str, Any], ...]:
        now = self._now()
        with self._uow_factory() as uow:
            actor = self._require_hr(
                uow,
                user_id=actor_user_id,
                permission=INTERVIEW_MANAGE,
                now=now,
                request_id=request_id,
            )
            panel = _panel_members(uow, interviewer_employee_ids)
            calendar = _calendar_for(window, self._calendars)
            busy = uow.scheduling.busy_intervals(
                employee_ids=interviewer_employee_ids, window=window
            )
            result = find_interview_slots(
                InterviewSlotRequest(
                    panel=panel,
                    window=window,
                    duration_minutes=duration_minutes,
                ),
                busy=busy,
                calendar=calendar,
            )
            self._audit(
                uow,
                profile=actor,
                now=now,
                action="read_access",
                entity_type="interview_slot",
                entity_id=None,
                after_state={"window": [window.starts_on.isoformat(), window.ends_on.isoformat()]},
                request_id=request_id,
            )
            uow.commit()
            return tuple(
                {
                    "start_at": slot.start_at.isoformat(),
                    "end_at": slot.end_at.isoformat(),
                    "timezone": "Europe/Chisinau",
                    "rank": slot.rank,
                    "reason_code": slot.reason_code,
                }
                for slot in result.slots
            )


class CreateInterview(HiringUseCase):
    def __init__(
        self, uow_factory: UnitOfWorkFactory, *, clock: Clock, calendars: CalendarProvider
    ) -> None:
        super().__init__(uow_factory, clock=clock)
        self._calendars = calendars

    def execute(
        self,
        *,
        actor_user_id: UUID,
        candidate_id: UUID,
        requisition_id: UUID,
        round_no: int,
        interviewer_employee_ids: tuple[UUID, ...],
        proposed_slots: tuple[ProposedSlot, ...],
        selected_slot_index: int | None,
        duration_minutes: int,
        mode: InterviewMode,
        idempotency_key: str,
        request_hash: str,
        method: str,
        path: str,
        request_id: str | None = None,
    ) -> HiringMutation:
        now = self._now()
        with self._uow_factory() as uow:
            actor = self._require_hr(
                uow,
                user_id=actor_user_id,
                permission=INTERVIEW_MANAGE,
                now=now,
                request_id=request_id,
            )
            replay = uow.idempotency.begin(
                organization_id=actor.organization_id,
                principal_id=actor.user_id,
                method=method,
                path=path,
                key=idempotency_key,
                request_hash=request_hash,
                now=now,
                ttl=self._ttl(),
            )
            if replay is not None:
                return HiringMutation(
                    body=dict(replay.response_body or {}),
                    status_code=replay.response_status or 201,
                    replayed=True,
                )
            candidate = uow.candidates.get(candidate_id)
            if candidate is None or candidate.requisition_id != requisition_id:
                raise ApplicationError("not_found", status=404)
            if candidate.status is not CandidateStatus.SCREENING:
                raise ApplicationError("interview_exists", status=409)
            if _active_interview(candidate) is not None:
                raise ApplicationError("interview_exists", status=409)
            if len(proposed_slots) != 3 or len(interviewer_employee_ids) < 2:
                raise ApplicationError("validation_failed", status=422)
            for employee_id in interviewer_employee_ids:
                if uow.directory.employee(employee_id) is None:
                    raise ApplicationError("validation_failed", status=422)
            window = _slot_window(proposed_slots)
            calendar = _calendar_for(window, self._calendars)
            busy = uow.scheduling.busy_intervals(
                employee_ids=interviewer_employee_ids, window=window
            )
            result = find_interview_slots(
                InterviewSlotRequest(
                    panel=_panel_members(uow, interviewer_employee_ids),
                    window=window,
                    duration_minutes=duration_minutes,
                ),
                busy=busy,
                calendar=calendar,
            )
            if len(result.slots) < 3:
                raise ApplicationError("validation_failed", status=422)
            engine_slots = result.slots[:3]
            index = selected_slot_index if selected_slot_index is not None else 0
            if not 0 <= index < len(engine_slots):
                raise ApplicationError("validation_failed", status=422)
            chosen = engine_slots[index]
            interview = Interview(
                id=uuid4(),
                organization_id=actor.organization_id,
                candidate_id=candidate.id,
                requisition_id=requisition_id,
                round=round_no,
                duration_minutes=duration_minutes,
                mode=mode,
                interviewer_employee_ids=interviewer_employee_ids,
                proposed_slots=tuple(
                    ProposedSlot(start_at=slot.start_at, end_at=slot.end_at)
                    for slot in engine_slots
                ),
                scheduled_at=chosen.start_at,
            )
            loaded_version = candidate.version
            candidate.schedule_interview(interview, now=now)
            uow.candidates.save(candidate, expected_version=loaded_version)
            self._audit(
                uow,
                profile=actor,
                now=now,
                action="interview.create",
                entity_type="interview",
                entity_id=interview.id,
                after_state={
                    "candidate_id": str(candidate.id),
                    "scheduled_at": chosen.start_at.isoformat(),
                    "interviewer_employee_ids": [str(item) for item in interviewer_employee_ids],
                },
                request_id=request_id,
            )
            self._publish(uow, candidate, organization_id=actor.organization_id)
            body = interview_view(candidate, interview)
            uow.idempotency.complete(
                principal_id=actor.user_id,
                key=idempotency_key,
                response_status=201,
                response_body=body,
                now=now,
            )
            uow.commit()
        return HiringMutation(body=body, status_code=201)


class SubmitScorecard(HiringUseCase):
    def execute(
        self,
        *,
        actor_user_id: UUID,
        interview_id: UUID,
        candidate_id: UUID,
        interviewer_user_id: UUID,
        recommendation: Recommendation,
        ratings: dict[str, int],
        summary: str,
        strengths: str | None,
        concerns: str | None,
        idempotency_key: str,
        request_hash: str,
        method: str,
        path: str,
        request_id: str | None = None,
    ) -> HiringMutation:
        now = self._now()
        with self._uow_factory() as uow:
            profile = self._profile(uow, actor_user_id)
            employee_id = require_actor_employee(profile)
            if interviewer_user_id != actor_user_id:
                raise ApplicationError("forbidden", status=403)
            replay = uow.idempotency.begin(
                organization_id=profile.organization_id,
                principal_id=profile.user_id,
                method=method,
                path=path,
                key=idempotency_key,
                request_hash=request_hash,
                now=now,
                ttl=self._ttl(),
            )
            if replay is not None:
                return HiringMutation(
                    body=dict(replay.response_body or {}),
                    status_code=replay.response_status or 201,
                    replayed=True,
                )
            candidate = uow.candidates.get_by_interview(interview_id)
            if candidate is None or candidate.id != candidate_id:
                raise ApplicationError("not_found", status=404)
            interview = candidate.interview(interview_id)
            if employee_id not in interview.interviewer_employee_ids:
                self._audit_denial(
                    uow,
                    organization_id=profile.organization_id,
                    user_id=profile.user_id,
                    now=now,
                    action="scorecard.submit",
                    denied=ApplicationError("forbidden", status=403),
                    request_id=request_id,
                    entity_id=interview_id,
                )
                raise ApplicationError("forbidden", status=403)
            loaded_version = candidate.version
            scorecard = candidate.submit_scorecard(
                scorecard_id=uuid4(),
                interview_id=interview_id,
                interviewer_user_id=actor_user_id,
                interviewer_employee_id=employee_id,
                recommendation=recommendation,
                ratings=ratings,
                summary=summary,
                strengths=strengths,
                concerns=concerns,
                now=now,
            )
            uow.candidates.save(candidate, expected_version=loaded_version)
            self._audit(
                uow,
                profile=profile,
                now=now,
                action="scorecard.submit",
                entity_type="scorecard",
                entity_id=scorecard.id,
                after_state={
                    "interview_id": str(interview_id),
                    "recommendation": recommendation.value,
                    "content_hash": scorecard.content_hash,
                },
                request_id=request_id,
            )
            self._publish(uow, candidate, organization_id=profile.organization_id)
            body = scorecard_view(candidate, scorecard)
            uow.idempotency.complete(
                principal_id=profile.user_id,
                key=idempotency_key,
                response_status=201,
                response_body=body,
                now=now,
            )
            uow.commit()
        return HiringMutation(body=body, status_code=201)
