"""Canonical offboarding vocabulary (SPEC/02 enums, SPEC/03 legal defaults)."""

from __future__ import annotations

from enum import StrEnum


class OffboardingReason(StrEnum):
    """Why the employment relationship ends (``offboarding_cases.reason``)."""

    RESIGNATION = "resignation"
    MUTUAL_AGREEMENT = "mutual_agreement"
    FIXED_TERM_END = "fixed_term_end"
    PROBATION_FAIL = "probation_fail"
    DISMISSAL = "dismissal"


class OffboardingStatus(StrEnum):
    """Canonical offboarding case state machine (SPEC/02 and SPEC/04)."""

    INITIATED = "initiated"
    NOTICE_RUNNING = "notice_running"
    HANDOVER = "handover"
    SETTLED = "settled"
    TERMINATED = "terminated"
    ARCHIVED = "archived"
    CANCELLED = "cancelled"


class OffboardingTaskStatus(StrEnum):
    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    DONE = "done"
    BLOCKED = "blocked"


class TaskType(StrEnum):
    ONBOARDING = "onboarding"
    OFFBOARDING = "offboarding"
    HANDOVER = "handover"
    DOCUMENT = "document"
    ACCESS_REVOCATION = "access_revocation"
    PAYROLL = "payroll"
    EXIT_INTERVIEW = "exit_interview"
    ASSET_RETURN = "asset_return"
    OTHER = "other"


class NoticeEffect(StrEnum):
    RESIGNATION = "resignation"
    TERMINATION = "termination"
    PROBATION_FAIL = "probation_fail"
    FIXED_TERM_END = "fixed_term_end"


class NoticeUnit(StrEnum):
    CALENDAR_DAYS = "calendar_days"
    WORKING_DAYS = "working_days"
    CALENDAR_MONTH = "calendar_month"


class PositionKind(StrEnum):
    """Art. 85 notice groups; ``employee`` is the general term."""

    EMPLOYEE = "employee"
    HEAD_OF_UNIT = "head_of_unit"
    DEPUTY = "deputy"
    CHIEF_ACCOUNTANT = "chief_accountant"
