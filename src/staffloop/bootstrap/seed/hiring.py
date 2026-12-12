"""Synthetic hiring seed (requisition, candidates, interview, scorecards) from SPEC/06_SEED.yaml."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

REQUISITION_ID = UUID("18000000-0000-4000-8000-000000000001")


def candidate_id(index: int) -> UUID:
    return UUID(f"19000000-0000-4000-8000-{index:012d}")


def interview_id(index: int) -> UUID:
    return UUID(f"1a000000-0000-4000-8000-{index:012d}")


def scorecard_id(index: int) -> UUID:
    return UUID(f"1b000000-0000-4000-8000-{index:012d}")


def requisition_row(
    organization_id: UUID,
    *,
    unit_ids: dict[str, UUID],
    employee_ids: dict[int, UUID],
    user_ids: dict[int, UUID],
) -> dict[str, Any]:
    return {
        "id": REQUISITION_ID,
        "organization_id": organization_id,
        "org_unit_id": unit_ids["DOCS"],
        "position_id": None,
        "code": "VAC-2026-001",
        "title": "Document Specialist (fixed-term, 6 months)",
        "headcount": 1,
        "term_type": "fixed_term",
        "fte": Decimal("1.00"),
        "salary_min": Decimal("13000.00"),
        "salary_max": Decimal("15500.00"),
        "currency": "MDL",
        "reason": "replacement",
        "target_start_date": date(2026, 7, 1),
        "hiring_manager_employee_id": employee_ids[4],
        "requested_by_user_id": user_ids[4],
        "approved_by_user_id": user_ids[1],
        "opened_at": datetime.fromisoformat("2026-05-20T10:00:00+03:00"),
        "closed_at": None,
        "filled_at": None,
        "created_at": datetime.fromisoformat("2026-05-19T16:00:00+03:00"),
        "updated_at": datetime.fromisoformat("2026-05-20T10:00:00+03:00"),
        "version": 0,
    }


def candidate_rows(
    organization_id: UUID,
    *,
    person_ids: dict[int, UUID],
    requisition_id: UUID,
) -> list[dict[str, Any]]:
    return [
        {
            "id": candidate_id(1),
            "organization_id": organization_id,
            "requisition_id": requisition_id,
            "person_id": person_ids[15],
            "first_name": "Alexandru",
            "last_name": "Ursu",
            "email": "alexandru.ursu@example.invalid",
            "phone": "+37300000101",
            "source": "referral",
            "status": "interview",
            "cv_document_id": None,
            "cv_parsed": {
                "summary": "Four years of dossier preparation and client coordination.",
                "experience_years": 4,
                "skills": [
                    "dossier preparation",
                    "client communication",
                    "RU/RO documentation",
                ],
                "citations": [
                    {
                        "field": "experience_years",
                        "source": "uploads/candidates/CAND-2026-001/cv.pdf#p1",
                    },
                    {
                        "field": "skills",
                        "source": "uploads/candidates/CAND-2026-001/cv.pdf#p2",
                    },
                ],
            },
            "applied_at": datetime.fromisoformat("2026-05-26T10:15:00+03:00"),
            "rejected_at": None,
            "rejection_reason": None,
            "created_at": datetime.fromisoformat("2026-05-26T10:15:00+03:00"),
            "updated_at": datetime.fromisoformat("2026-06-05T12:00:00+03:00"),
            "version": 0,
        },
        {
            "id": candidate_id(2),
            "organization_id": organization_id,
            "requisition_id": requisition_id,
            "person_id": person_ids[16],
            "first_name": "Diana",
            "last_name": "Popa",
            "email": "diana.popa@example.invalid",
            "phone": "+37300000102",
            "source": "job_board",
            "status": "screening",
            "cv_document_id": None,
            "cv_parsed": None,
            "applied_at": datetime.fromisoformat("2026-06-02T14:40:00+03:00"),
            "rejected_at": None,
            "rejection_reason": None,
            "created_at": datetime.fromisoformat("2026-06-02T14:40:00+03:00"),
            "updated_at": datetime.fromisoformat("2026-06-02T14:40:00+03:00"),
            "version": 0,
        },
        {
            "id": candidate_id(3),
            "organization_id": organization_id,
            "requisition_id": requisition_id,
            "person_id": person_ids[17],
            "first_name": "Mihai",
            "last_name": "Gavril",
            "email": "mihai.gavril@example.invalid",
            "phone": "+37300000103",
            "source": "job_board",
            "status": "rejected",
            "cv_document_id": None,
            "cv_parsed": None,
            "applied_at": datetime.fromisoformat("2026-05-27T09:05:00+03:00"),
            "rejected_at": datetime.fromisoformat("2026-06-05T16:30:00+03:00"),
            "rejection_reason": (
                "Insufficient dossier coordination experience for this role band."
            ),
            "created_at": datetime.fromisoformat("2026-05-27T09:05:00+03:00"),
            "updated_at": datetime.fromisoformat("2026-06-05T16:30:00+03:00"),
            "version": 0,
        },
    ]


def interview_row(
    organization_id: UUID,
    *,
    employee_ids: dict[int, UUID],
    candidate_id_value: UUID,
    requisition_id: UUID,
) -> dict[str, Any]:
    return {
        "id": interview_id(1),
        "organization_id": organization_id,
        "candidate_id": candidate_id_value,
        "requisition_id": requisition_id,
        "round": 1,
        "scheduled_at": datetime.fromisoformat("2026-06-18T10:00:00+03:00"),
        "duration_minutes": 60,
        "mode": "video",
        "interviewer_employee_ids": [employee_ids[4], employee_ids[5]],
        "proposed_slots": [
            {
                "rank": 1,
                "starts_at": "2026-06-18T10:00:00+03:00",
                "score": 0.95,
                "reasons": [
                    "both interviewers free",
                    "no blackout",
                    "candidate confirmed",
                ],
            },
            {
                "rank": 2,
                "starts_at": "2026-06-17T10:00:00+03:00",
                "score": 0.8,
                "reasons": ["panel free", "candidate asked for an earlier option"],
            },
            {
                "rank": 3,
                "starts_at": "2026-06-19T14:00:00+03:00",
                "score": 0.7,
                "reasons": ["panel partially free", "later in the week"],
            },
        ],
        "completed_at": None,
        "cancelled_at": None,
        "created_at": datetime.fromisoformat("2026-06-05T12:05:00+03:00"),
        "updated_at": datetime.fromisoformat("2026-06-05T12:05:00+03:00"),
        "version": 0,
    }


def scorecard_rows(
    organization_id: UUID,
    *,
    employee_ids: dict[int, UUID],
    user_ids: dict[int, UUID],
    interview_id_value: UUID,
) -> list[dict[str, Any]]:
    return [
        {
            "id": scorecard_id(1),
            "organization_id": organization_id,
            "interview_id": interview_id_value,
            "interviewer_user_id": user_ids[5],
            "interviewer_employee_id": employee_ids[5],
            "is_blind": True,
            "recommendation": "hire",
            "ratings": {
                "dossier_accuracy": 4,
                "client_communication": 4,
                "tooling": 3,
                "autonomy": 3,
            },
            "strengths": "Fast, precise dossier checks; calm with clients.",
            "concerns": "Limited experience with the internal case tool.",
            "summary": (
                "Strong dossier accuracy and clear client communication; tooling depth needs "
                "onboarding support."
            ),
            "content_hash": "069c9f791d361d5167c9d20e6288bbcf9ca49686e52857e7cac1ca18803f07ef",
            "submitted_at": datetime.fromisoformat("2026-06-18T11:05:00+03:00"),
            "created_at": datetime.fromisoformat("2026-06-18T11:05:00+03:00"),
            "updated_at": datetime.fromisoformat("2026-06-18T11:05:00+03:00"),
            "version": 0,
        },
        {
            "id": scorecard_id(2),
            "organization_id": organization_id,
            "interview_id": interview_id_value,
            "interviewer_user_id": user_ids[4],
            "interviewer_employee_id": employee_ids[4],
            "is_blind": True,
            "recommendation": None,
            "ratings": None,
            "strengths": None,
            "concerns": None,
            "summary": None,
            "content_hash": None,
            "submitted_at": None,
            "created_at": datetime.fromisoformat("2026-06-18T11:00:00+03:00"),
            "updated_at": datetime.fromisoformat("2026-06-18T11:00:00+03:00"),
            "version": 0,
        },
    ]
