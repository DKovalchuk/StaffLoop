"""API-shaped read models for the hiring use cases (SPEC/04 hiring schemas).

The builders are pure functions over aggregates; they never touch a session. Money amounts
are strings with two decimals, as the canonical ``Money`` schema requires.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime
from typing import Any
from uuid import UUID

from staffloop.application.ports.hiring import RequisitionFormOptions
from staffloop.domain.documents_notifications.document import Document
from staffloop.domain.hiring.candidate import (
    Candidate,
    Interview,
    InterviewSummary,
    Scorecard,
    interview_summary,
)
from staffloop.domain.hiring.cv_profile import CvProfile
from staffloop.domain.hiring.offer import Offer
from staffloop.domain.hiring.onboarding import OnboardingTask
from staffloop.domain.hiring.requisition import Requisition
from staffloop.domain.hiring.scoring import criteria_payload


def money(amount: Any, currency: str) -> dict[str, str]:
    return {"amount": f"{amount:.2f}", "currency": currency}


def page_meta(*, page: int, page_size: int, total: int) -> dict[str, int]:
    pages = (total + page_size - 1) // page_size if total else 0
    return {"page": page, "page_size": page_size, "total": total, "pages": pages}


def requisition_view(requisition: Requisition, *, filled_count: int) -> dict[str, Any]:
    view: dict[str, Any] = {
        "id": str(requisition.id),
        "title": requisition.title,
        "org_unit_id": str(requisition.org_unit_id),
        "position_id": str(requisition.position_id) if requisition.position_id else None,
        "headcount": requisition.headcount,
        "term_type": requisition.term_type.value,
        "fte": float(requisition.fte.value),
        "filled_count": filled_count,
        "is_open": requisition.is_open,
        "hiring_manager_employee_id": str(requisition.hiring_manager_employee_id),
        "created_at": requisition.created_at.isoformat(),
        "version": requisition.version,
    }
    if requisition.salary_min is not None:
        view["salary_min"] = money(requisition.salary_min.amount, requisition.salary_min.currency)
        view["salary_max"] = money(requisition.salary_max.amount, requisition.salary_max.currency)
    return view


def requisition_status(requisition: Requisition) -> str:
    """Derive the P08a row status from the aggregate timestamps (SPEC/02 Requisition).

    The aggregate has no status enum: ``draft`` means not opened, ``open`` means opened and
    not closed, and a closed requisition is ``filled`` only when a hire closed it.
    """
    if requisition.opened_at is None:
        return "draft"
    if requisition.closed_at is None:
        return "open"
    return "filled" if requisition.filled_at is not None else "closed"


def requisition_board_view(
    requisition: Requisition,
    *,
    now: datetime,
    org_unit_name: str,
    position_name: str | None,
    filled_count: int,
    candidate_count: int,
) -> dict[str, Any]:
    """The API view plus the P08a table facts that are not part of the JSON contract."""
    view = requisition_view(requisition, filled_count=filled_count)
    view.update(
        {
            "org_unit_name": org_unit_name,
            "position_name": position_name,
            "status": requisition_status(requisition),
            "age_days": max(0, (now.date() - requisition.created_at.date()).days),
            "candidate_count": candidate_count,
        }
    )
    return view


def requisition_form_options_view(options: RequisitionFormOptions) -> dict[str, Any]:
    return {
        "org_units": [{"value": item.value, "label": item.label} for item in options.org_units],
        "positions": [{"value": item.value, "label": item.label} for item in options.positions],
        "managers": [{"value": item.value, "label": item.label} for item in options.managers],
    }


def cv_profile_view(profile: CvProfile | None) -> dict[str, Any] | None:
    return profile.to_payload() if profile is not None else None


def interview_context_view(
    candidate: Candidate, interview: Interview, *, viewer_user_id: UUID
) -> dict[str, Any]:
    visible = candidate.visible_scorecards(interview.id, viewer_user_id=viewer_user_id)
    my_scorecard = next(
        (card for card in visible if card.interviewer_user_id == viewer_user_id), None
    )
    return {
        "interview_id": str(interview.id),
        "candidate_id": str(candidate.id),
        "requisition_id": str(interview.requisition_id),
        "round": interview.round,
        "scheduled_at": interview.scheduled_at.isoformat() if interview.scheduled_at else None,
        "duration_minutes": interview.duration_minutes,
        "mode": interview.mode.value,
        "proposed_slots": [slot.to_payload() for slot in interview.proposed_slots],
        "scorecard_state": candidate.scorecard_state(interview.id).value,
        "scorecards_submitted": len(
            [
                card
                for card in candidate.scorecards
                if card.interview_id == interview.id and card.submitted
            ]
        ),
        "blind": True,
        "can_view_other_scorecard": False,
        "my_scorecard": {
            "submitted": my_scorecard is not None,
            "submitted_at": (
                my_scorecard.submitted_at.isoformat()
                if my_scorecard is not None and my_scorecard.submitted_at
                else None
            ),
        },
        "criteria": criteria_payload(),
    }


def interview_view(candidate: Candidate, interview: Interview) -> dict[str, Any]:
    return {
        "id": str(interview.id),
        "candidate_id": str(candidate.id),
        "requisition_id": str(interview.requisition_id),
        "round": interview.round,
        "interviewer_employee_ids": [str(item) for item in interview.interviewer_employee_ids],
        "proposed_slots": [slot.to_payload() for slot in interview.proposed_slots],
        "selected_slot_index": interview.selected_slot_index,
        "scheduled_at": interview.scheduled_at.isoformat() if interview.scheduled_at else None,
        "duration_minutes": interview.duration_minutes,
        "mode": interview.mode.value,
        "scorecards_submitted": len(
            [
                card
                for card in candidate.scorecards
                if card.interview_id == interview.id and card.submitted
            ]
        ),
        "blind": True,
        "created_at": interview.created_at.isoformat() if interview.created_at else None,
    }


def candidate_view(
    candidate: Candidate,
    *,
    viewer_user_id: UUID | None = None,
    interview_id: UUID | None = None,
) -> dict[str, Any]:
    view: dict[str, Any] = {
        "id": str(candidate.id),
        "requisition_id": str(candidate.requisition_id),
        "first_name": candidate.first_name,
        "last_name": candidate.last_name,
        "email": candidate.email,
        "phone": candidate.phone,
        "status": candidate.status.value,
        "profile": cv_profile_view(candidate.cv_profile),
        "applied_at": candidate.applied_at.isoformat(),
        "created_at": candidate.created_at.isoformat(),
        "version": candidate.version,
    }
    selected_interview: Interview | None = None
    if interview_id is not None:
        try:
            selected_interview = candidate.interview(interview_id)
        except Exception:  # noqa: BLE001 - an unknown interview simply omits the context
            selected_interview = None
    if selected_interview is not None and viewer_user_id is not None:
        view["interview_context"] = interview_context_view(
            candidate, selected_interview, viewer_user_id=viewer_user_id
        )
    return view


def candidate_board_view(
    candidate: Candidate,
    *,
    requisition_title: str,
    requisition_open: bool,
    viewer_user_id: UUID | None = None,
    viewer_employee_id: UUID | None = None,
) -> dict[str, Any]:
    """The P08b card facts; the JSON API keeps its own ``candidate_view`` contract.

    ``scorecards_done`` counts submitted cards for the latest interview round only; the raw
    scorecard content is never part of this view (the blind rule stays server-side).
    """
    latest = max(candidate.interviews, key=lambda item: item.round, default=None)
    summary = interview_summary(candidate, latest.id) if latest is not None else None
    if latest is None:
        submitted = 0
        total = 0
        state = "open"
    else:
        submitted = len(
            [
                card
                for card in candidate.scorecards
                if card.interview_id == latest.id and card.submitted
            ]
        )
        total = len(latest.interviewer_employee_ids)
        state = candidate.scorecard_state(latest.id).value
    return {
        "id": str(candidate.id),
        "first_name": candidate.first_name,
        "last_name": candidate.last_name,
        "email": candidate.email,
        "phone": candidate.phone,
        "source": candidate.source,
        "status": candidate.status.value,
        "requisition_id": str(candidate.requisition_id),
        "requisition_title": requisition_title,
        "requisition_open": requisition_open,
        "applied_at": candidate.applied_at.isoformat(),
        "scorecard_state": state,
        "scorecards_done": submitted,
        "scorecards_total": total,
        "both_submitted": summary.both_submitted if summary is not None else False,
        "dissent_detected": summary.dissent_detected if summary is not None else False,
        "viewer_is_interviewer": bool(
            latest is not None
            and viewer_employee_id is not None
            and viewer_employee_id in latest.interviewer_employee_ids
        ),
        "my_scorecard_submitted": bool(
            latest is not None
            and viewer_user_id is not None
            and any(
                card.interview_id == latest.id
                and card.interviewer_user_id == viewer_user_id
                and card.submitted
                for card in candidate.scorecards
            )
        ),
        "interview_id": str(latest.id) if latest is not None else None,
        "interview_scheduled_at": (
            latest.scheduled_at.isoformat()
            if latest is not None and latest.scheduled_at is not None
            else None
        ),
        "interview_mode": latest.mode.value if latest is not None else None,
        "interview_duration_minutes": (latest.duration_minutes if latest is not None else 0),
        "interview_interviewer_ids": (
            [str(item) for item in latest.interviewer_employee_ids] if latest is not None else []
        ),
        "profile": cv_profile_view(candidate.cv_profile),
    }


def candidate_scoped_view(
    candidate: Candidate,
    *,
    interview_id: UUID,
    viewer_user_id: UUID,
) -> dict[str, Any]:
    """UI-only projection for the D-57 scoped interviewer page.

    The JSON interviewer read path keeps the API-shaped ``candidate_view``; this projection
    adds the panel size and the both-submitted/dissent flags the page needs. It is never
    returned by the API.
    """
    view = candidate_view(candidate, viewer_user_id=viewer_user_id, interview_id=interview_id)
    interview = candidate.interview(interview_id)
    summary = interview_summary(candidate, interview_id)
    view["panel_size"] = len(interview.interviewer_employee_ids)
    view["both_submitted"] = summary.both_submitted
    view["dissent_detected"] = summary.dissent_detected
    return view


def scorecard_view(candidate: Candidate, scorecard: Scorecard) -> dict[str, Any]:
    summary = interview_summary(candidate, scorecard.interview_id)
    return {
        "id": str(scorecard.id),
        "interview_id": str(scorecard.interview_id),
        "candidate_id": str(candidate.id),
        "interviewer_user_id": str(scorecard.interviewer_user_id),
        "interviewer_employee_id": str(scorecard.interviewer_employee_id),
        "is_blind": scorecard.is_blind,
        "recommendation": (
            scorecard.recommendation.value if scorecard.recommendation is not None else None
        ),
        "submitted_at": scorecard.submitted_at.isoformat() if scorecard.submitted_at else None,
        "locked": scorecard.submitted,
        "both_submitted": summary.both_submitted,
        "dissent_detected": summary.dissent_detected,
    }


def offer_view(offer: Offer, *, document: Mapping[str, Any] | None) -> dict[str, Any]:
    return {
        "id": str(offer.id),
        "offer_no": offer.offer_no,
        "candidate_id": str(offer.candidate_id),
        "status": offer.status.value,
        "start_date": offer.start_date.isoformat(),
        "salary": money(offer.salary.amount, offer.salary.currency),
        "probation_end_date": (
            offer.probation_end_date.isoformat() if offer.probation_end_date else None
        ),
        "expires_at": offer.expires_at.isoformat(),
        "document": dict(document) if document is not None else None,
        "version": offer.version,
    }


def offer_accept_link(document_id: object, token: str) -> str:
    """The P13 document URL carrying the one-time offer token (SPEC/05 §5.13)."""
    return f"/documents/{document_id}?offer_token={token}"


def lifecycle_task_view(task: OnboardingTask) -> dict[str, Any]:
    return {
        "id": str(task.id),
        "task_type": task.task_type,
        "title": task.title,
        "description": None,
        "assigned_user_id": str(task.assigned_user_id) if task.assigned_user_id else None,
        "status": task.status.value,
        "due_at": task.due_at.isoformat() if task.due_at else None,
        "blocked_reason": task.blocked_reason,
        "completed_at": task.completed_at.isoformat() if task.completed_at else None,
        "completed_by_user_id": None,
        "sequence": task.sequence,
        "version": task.version,
    }


def employee_summary_view(
    *,
    employee_id: UUID,
    status: str,
    org_unit_id: UUID,
    position_id: UUID | None,
    manager_employee_id: UUID | None,
    fte: Any,
) -> dict[str, Any]:
    return {
        "id": str(employee_id),
        "status": status,
        "org_unit_id": str(org_unit_id),
        "position_id": str(position_id) if position_id else None,
        "manager_employee_id": str(manager_employee_id) if manager_employee_id else None,
        "fte": float(fte),
    }


def cv_parse_view(
    *,
    candidate: Candidate,
    profile: CvProfile,
    degraded: bool,
    model: str | None,
) -> dict[str, Any]:
    return {
        "candidate_id": str(candidate.id),
        "profile": profile.to_payload(),
        "degraded": degraded,
        "requires_human_review": True,
        "model": model,
        "status": candidate.status.value,
    }


def scorecard_summary_view(summary: InterviewSummary) -> dict[str, Any]:
    return {
        "interview_id": str(summary.interview_id),
        "state": summary.state.value,
        "scorecards_submitted": summary.scorecards_submitted,
        "both_submitted": summary.both_submitted,
        "dissent_detected": summary.dissent_detected,
        "recommendations": [
            {"interviewer_user_id": str(user_id), "recommendation": recommendation.value}
            for user_id, recommendation in summary.recommendations
        ],
    }


def document_meta_view(document: Document) -> dict[str, Any]:
    return {
        "id": str(document.id),
        "family": document.family.value,
        "locale": document.locale,
        "employee_id": str(document.employee_id) if document.employee_id else None,
        "candidate_id": str(document.candidate_id) if document.candidate_id else None,
        "status": document.status.value,
        "generated_at": document.generated_at.isoformat(),
        "order_type": document.order_type.value if document.order_type else None,
        "template_version": document.template_version,
        "template_sha256": document.template_sha256,
        "sha256": document.sha256,
        "file_name": document.file_name,
    }
