"""Explicit mappers between hiring aggregates and their SQL rows.

Rows are plain mappings from SQLAlchemy; the mappers never import the session or the ORM.
Legacy seed shapes (``starts_at`` without ``end_at``, citation objects without a quote) are
read defensively: a row never crashes a board read, and a write always uses the canonical
shape.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any
from uuid import UUID

from staffloop.domain.hiring.candidate import (
    Candidate,
    CandidateStatus,
    Interview,
    InterviewMode,
    ProposedSlot,
    Recommendation,
    Scorecard,
    datum,
)
from staffloop.domain.hiring.cv_profile import CvProfile
from staffloop.domain.hiring.offer import Offer, OfferStatus
from staffloop.domain.hiring.onboarding import LifecycleTaskStatus, OnboardingTask
from staffloop.domain.hiring.requisition import Requisition
from staffloop.domain.people.contract import ContractTerm
from staffloop.domain.shared.value_objects import Fte, Money


def _slots(payload: object, *, duration_minutes: int) -> tuple[ProposedSlot, ...]:
    items = payload if isinstance(payload, list) else []
    slots: list[ProposedSlot] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        start = datum(item.get("start_at", item.get("starts_at")))
        end = item.get("end_at")
        slots.append(
            ProposedSlot(
                start_at=start,
                end_at=(
                    datum(end) if end is not None else start + timedelta(minutes=duration_minutes)
                ),
                timezone=str(item.get("timezone", "Europe/Chisinau")),
            )
        )
    return tuple(slots)


def requisition_to_domain(row: Any) -> Requisition:
    return Requisition.reconstitute(
        id=row.id,
        version=row.version,
        organization_id=row.organization_id,
        org_unit_id=row.org_unit_id,
        position_id=row.position_id,
        code=row.code,
        title=row.title,
        headcount=row.headcount,
        term_type=ContractTerm(row.term_type),
        fte=Fte(row.fte),
        salary_min=Money(amount=row.salary_min, currency=row.currency),
        salary_max=Money(amount=row.salary_max, currency=row.currency),
        reason=row.reason,
        target_start_date=row.target_start_date,
        hiring_manager_employee_id=row.hiring_manager_employee_id,
        requested_by_user_id=row.requested_by_user_id,
        approved_by_user_id=row.approved_by_user_id,
        opened_at=row.opened_at,
        closed_at=row.closed_at,
        filled_at=row.filled_at,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def requisition_to_row(requisition: Requisition) -> dict[str, Any]:
    return {
        "id": requisition.id,
        "organization_id": requisition.organization_id,
        "org_unit_id": requisition.org_unit_id,
        "position_id": requisition.position_id,
        "code": requisition.code,
        "title": requisition.title,
        "headcount": requisition.headcount,
        "term_type": requisition.term_type.value,
        "fte": requisition.fte.value,
        "salary_min": requisition.salary_min.amount,
        "salary_max": requisition.salary_max.amount,
        "currency": requisition.salary_min.currency,
        "reason": requisition.reason,
        "target_start_date": requisition.target_start_date,
        "hiring_manager_employee_id": requisition.hiring_manager_employee_id,
        "requested_by_user_id": requisition.requested_by_user_id,
        "approved_by_user_id": requisition.approved_by_user_id,
        "opened_at": requisition.opened_at,
        "closed_at": requisition.closed_at,
        "filled_at": requisition.filled_at,
        "created_at": requisition.created_at,
        "updated_at": requisition.updated_at,
        "version": requisition.version,
    }


def interview_to_domain(row: Any) -> Interview:
    return Interview(
        id=row.id,
        organization_id=row.organization_id,
        candidate_id=row.candidate_id,
        requisition_id=row.requisition_id,
        round=row.round,
        duration_minutes=row.duration_minutes,
        mode=InterviewMode(row.mode),
        interviewer_employee_ids=tuple(UUID(str(item)) for item in row.interviewer_employee_ids),
        proposed_slots=_slots(row.proposed_slots, duration_minutes=row.duration_minutes),
        scheduled_at=row.scheduled_at,
        completed_at=row.completed_at,
        cancelled_at=row.cancelled_at,
        created_at=row.created_at,
        updated_at=row.updated_at,
        version=row.version,
    )


def interview_to_row(interview: Interview) -> dict[str, Any]:
    return {
        "id": interview.id,
        "organization_id": interview.organization_id,
        "candidate_id": interview.candidate_id,
        "requisition_id": interview.requisition_id,
        "round": interview.round,
        "scheduled_at": interview.scheduled_at,
        "duration_minutes": interview.duration_minutes,
        "mode": interview.mode.value,
        "interviewer_employee_ids": [str(item) for item in interview.interviewer_employee_ids],
        "proposed_slots": [slot.to_payload() for slot in interview.proposed_slots],
        "completed_at": interview.completed_at,
        "cancelled_at": interview.cancelled_at,
        "created_at": interview.created_at,
        "updated_at": interview.updated_at,
        "version": interview.version,
    }


def scorecard_to_domain(row: Any) -> Scorecard:
    ratings = row.ratings
    return Scorecard(
        id=row.id,
        organization_id=row.organization_id,
        interview_id=row.interview_id,
        interviewer_user_id=row.interviewer_user_id,
        interviewer_employee_id=row.interviewer_employee_id,
        is_blind=row.is_blind,
        recommendation=Recommendation(row.recommendation) if row.recommendation else None,
        ratings=dict(ratings) if isinstance(ratings, dict) else None,
        strengths=row.strengths,
        concerns=row.concerns,
        summary=row.summary,
        content_hash=row.content_hash,
        submitted_at=row.submitted_at,
        created_at=row.created_at,
        updated_at=row.updated_at,
        version=row.version,
    )


def scorecard_to_row(scorecard: Scorecard) -> dict[str, Any]:
    return {
        "id": scorecard.id,
        "organization_id": scorecard.organization_id,
        "interview_id": scorecard.interview_id,
        "interviewer_user_id": scorecard.interviewer_user_id,
        "interviewer_employee_id": scorecard.interviewer_employee_id,
        "is_blind": scorecard.is_blind,
        "recommendation": scorecard.recommendation.value if scorecard.recommendation else None,
        "ratings": scorecard.ratings,
        "strengths": scorecard.strengths,
        "concerns": scorecard.concerns,
        "summary": scorecard.summary,
        "content_hash": scorecard.content_hash,
        "submitted_at": scorecard.submitted_at,
        "created_at": scorecard.created_at,
        "updated_at": scorecard.updated_at,
        "version": scorecard.version,
    }


def candidate_to_domain(
    row: Any, interview_rows: list[Any], scorecard_rows: list[Any]
) -> Candidate:
    profile = CvProfile.from_payload(dict(row.cv_parsed)) if row.cv_parsed else None
    return Candidate.reconstitute(
        id=row.id,
        version=row.version,
        organization_id=row.organization_id,
        requisition_id=row.requisition_id,
        person_id=row.person_id,
        first_name=row.first_name,
        last_name=row.last_name,
        email=row.email,
        phone=row.phone,
        source=row.source,
        status=CandidateStatus(row.status),
        cv_profile=profile,
        applied_at=row.applied_at,
        rejected_at=row.rejected_at,
        rejection_reason=row.rejection_reason,
        created_at=row.created_at,
        updated_at=row.updated_at,
        interviews=tuple(interview_to_domain(item) for item in interview_rows),
        scorecards=tuple(scorecard_to_domain(item) for item in scorecard_rows),
    )


def candidate_to_row(candidate: Candidate) -> dict[str, Any]:
    return {
        "id": candidate.id,
        "organization_id": candidate.organization_id,
        "requisition_id": candidate.requisition_id,
        "person_id": candidate.person_id,
        "first_name": candidate.first_name,
        "last_name": candidate.last_name,
        "email": candidate.email,
        "phone": candidate.phone,
        "source": candidate.source,
        "status": candidate.status.value,
        "cv_parsed": candidate.cv_profile.to_payload() if candidate.cv_profile else None,
        "applied_at": candidate.applied_at,
        "rejected_at": candidate.rejected_at,
        "rejection_reason": candidate.rejection_reason,
        "created_at": candidate.created_at,
        "updated_at": candidate.updated_at,
        "version": candidate.version,
    }


def offer_to_domain(row: Any) -> Offer:
    return Offer.reconstitute(
        id=row.id,
        version=row.version,
        organization_id=row.organization_id,
        candidate_id=row.candidate_id,
        requisition_id=row.requisition_id,
        offer_no=row.offer_no,
        status=OfferStatus(row.status),
        position_id=row.position_id,
        org_unit_id=row.org_unit_id,
        work_schedule_id=row.work_schedule_id,
        term_type=ContractTerm(row.term_type),
        fte=Fte(row.fte),
        salary=Money(amount=row.salary_amount, currency=row.currency),
        start_date=row.start_date,
        end_date=row.end_date,
        probation_end_date=row.probation_end_date,
        expires_at=row.expires_at,
        sent_at=row.sent_at,
        responded_at=row.responded_at,
        acceptance_token_hash=row.acceptance_token_hash,
        token_expires_at=row.token_expires_at,
        document_id=row.document_id,
        created_by_user_id=row.created_by_user_id,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def offer_to_row(offer: Offer) -> dict[str, Any]:
    return {
        "id": offer.id,
        "organization_id": offer.organization_id,
        "candidate_id": offer.candidate_id,
        "requisition_id": offer.requisition_id,
        "offer_no": offer.offer_no,
        "status": offer.status.value,
        "position_id": offer.position_id,
        "org_unit_id": offer.org_unit_id,
        "work_schedule_id": offer.work_schedule_id,
        "term_type": offer.term_type.value,
        "fte": offer.fte.value,
        "salary_amount": offer.salary.amount,
        "currency": offer.salary.currency,
        "start_date": offer.start_date,
        "end_date": offer.end_date,
        "probation_end_date": offer.probation_end_date,
        "expires_at": offer.expires_at,
        "sent_at": offer.sent_at,
        "responded_at": offer.responded_at,
        "acceptance_token_hash": offer.acceptance_token_hash,
        "token_expires_at": offer.token_expires_at,
        "document_id": offer.document_id,
        "created_by_user_id": offer.created_by_user_id,
        "created_at": offer.created_at,
        "updated_at": offer.updated_at,
        "version": offer.version,
    }


def onboarding_task_to_domain(row: Any) -> OnboardingTask:
    return OnboardingTask.reconstitute(
        id=row.id,
        version=row.version,
        organization_id=row.organization_id,
        employee_id=row.employee_id,
        task_type=row.task_type,
        title=row.title,
        status=LifecycleTaskStatus(row.status),
        sequence=row.sequence,
        assigned_user_id=row.assigned_user_id,
        due_at=row.due_at,
        completed_at=row.completed_at,
        blocked_reason=row.blocked_reason,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def onboarding_task_to_row(task: OnboardingTask) -> dict[str, Any]:
    return {
        "id": task.id,
        "organization_id": task.organization_id,
        "employee_id": task.employee_id,
        "task_type": task.task_type,
        "title": task.title,
        "assigned_user_id": task.assigned_user_id,
        "status": task.status.value,
        "due_at": task.due_at,
        "completed_at": task.completed_at,
        "blocked_reason": task.blocked_reason,
        "sequence": task.sequence,
        "created_at": task.created_at,
        "updated_at": task.updated_at,
        "version": task.version,
    }


def schedule_to_domain(row: Any) -> Any:
    """Map a ``work_schedules`` row to the availability ``WorkSchedule`` value object."""
    from staffloop.domain.availability.schedule import ScheduleKind, WorkSchedule

    workdays = row.workdays if isinstance(row.workdays, list) else ()
    return WorkSchedule(
        id=row.id,
        code=row.code,
        kind=ScheduleKind(row.kind),
        timezone=row.timezone,
        effective_from=row.effective_from,
        effective_to=row.effective_to,
        weekly_hours=row.weekly_hours,
        daily_hours=row.daily_hours,
        workdays=tuple(int(item) for item in workdays),
        break_minutes=row.break_minutes,
        fte=row.fte,
        rotation_cycle_days=row.rotation_cycle_days,
        rotation_on_days=row.rotation_on_days,
        rotation_anchor_date=row.rotation_anchor_date,
    )


def utc_instant(value: datetime) -> datetime:
    """Return an aware instant in UTC (test/read helper)."""
    return value.astimezone(tz=None)
